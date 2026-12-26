<?php
require_once '/srv/phorge/scripts/__init_script__.php';

function checkLab($ok, $reason) {
  if (!$ok) {
    throw new RuntimeException($reason);
  }
}

function scheduled($name) {
  return id(new PhabricatorWorkerActiveTask())->loadAllWhere(
    'taskClass = %s', $name);
}

$publish = PhabricatorApplicationTransactionPublishWorker::class;
$send = PhabricatorMetaMTAWorker::class;
$state = '/tmp/batch.json';

if ($argv[1] === 'users') {
  foreach (['a', 'b'] as $key) {
    $user = id(new PhabricatorUser())
      ->setIsApproved(1)
      ->setUsername('fixture'.$key)
      ->setRealname('User '.strtoupper($key));
    $address = id(new PhabricatorUserEmail())
      ->setAddress($key.'@example.test')
      ->setIsVerified(1);
    id(new PhabricatorUserEditor())
      ->setActor(PhabricatorUser::getOmnipotentUser())
      ->createNewUser($user, $address);
  }
  exit(0);
}

$users = [];
foreach (['A', 'B'] as $key) {
  $users[$key] = id(new PhabricatorPeopleQuery())
    ->setViewer(PhabricatorUser::getOmnipotentUser())
    ->withUsernames(['fixture'.strtolower($key)])
    ->needUserSettings(true)
    ->executeOne();
}

if ($argv[1] === 'events') {
  checkLab(!scheduled($publish) && !scheduled($send), 'Pending notifications.');
  $data = ['batch' => $argv[2], 'events' => []];
  foreach (['A', 'B', 'AB'] as $audience) {
    $label = 'U2-'.$argv[2].'-'.$audience;
    $author = $users[$audience[0]];
    $invitees = [];
    foreach (str_split($audience) as $key) {
      $invitees[] = $users[$key]->getPHID();
    }
    $event = PhabricatorCalendarEvent::initializeNewCalendarEvent($author)
      ->setViewPolicy(PhabricatorPolicies::POLICY_NOONE);
    $transactions = [
      id(new PhabricatorCalendarEventTransaction())
        ->setTransactionType(PhabricatorTransactions::TYPE_CREATE),
    ];
    foreach ([
      PhabricatorCalendarEventNameTransaction::TRANSACTIONTYPE => $label,
      PhabricatorCalendarEventDescriptionTransaction::TRANSACTIONTYPE => 'Agenda '.$label.'.',
      PhabricatorCalendarEventInviteTransaction::TRANSACTIONTYPE => $invitees,
    ] as $type => $value) {
      $transactions[] = id(new PhabricatorCalendarEventTransaction())
        ->setTransactionType($type)
        ->setNewValue($value);
    }
    id(new PhabricatorCalendarEventEditor())
      ->setActor($author)
      ->setContentSource(PhabricatorContentSource::newForSource(PhabricatorConsoleContentSource::SOURCECONST))
      ->applyTransactions($event, $transactions);
    foreach ($users as $role => $viewer) {
      $visible = id(new PhabricatorCalendarEventQuery())
        ->setViewer($viewer)
        ->withIDs([$event->getID()])
        ->execute();
      checkLab((bool)$visible === str_contains($audience, $role), 'Event permission mismatch.');
    }
    $data['events'][$audience] = ['label' => $label, 'phid' => $event->getPHID()];
  }
  $publishers = scheduled($publish);
  checkLab(count($publishers) === 3 && !scheduled($send), 'Expected three queued events.');
  $data['publish'] = array_keys($publishers);
  file_put_contents($state, json_encode($data, JSON_THROW_ON_ERROR));
  exit(0);
}

$data = json_decode(file_get_contents($state), true, 512, JSON_THROW_ON_ERROR);
$publishing = $argv[1] === 'queued';
$taskClass = $publishing ? $publish : $send;
checkLab(!scheduled($taskClass), 'Pending worker.');
foreach ($data[$publishing ? 'publish' : 'send'] as $id) {
  $task = id(new PhabricatorWorkerArchiveTask())->load($id);
  checkLab($task && $task->getTaskClass() === $taskClass &&
    (int)$task->getResult() === PhabricatorWorkerArchiveTask::RESULT_SUCCESS, 'Unsuccessful worker.');
}
if ($publishing) {
  $data['send'] = array_keys(scheduled($send));
  checkLab(count($data['send']) === 4, 'Expected four queued delivery tasks.');
  file_put_contents($state, json_encode($data, JSON_THROW_ON_ERROR));
}

$report = ['batch' => $data['batch'], 'publish' => count($data['publish']),
  'send' => count($data['send']), 'events' => []];
foreach ($data['events'] as $audience => $event) {
  $mail = id(new PhabricatorMetaMTAMail())->loadAllWhere('relatedPHID = %s', $event['phid']);
  $delivered = [];
  foreach ($mail as $message) {
    $roles = [];
    foreach ($users as $key => $user) {
      $roles[$user->getPHID()] = $key;
    }
    // buildRecipientList() also includes the sender for rendering.
    $list = array_merge($message->getToPHIDs(), $message->getCcPHIDs());
    checkLab(!$message->getRawToAddresses() && count($list) === 1 &&
      isset($roles[head($list)]) && in_array(head($list), $message->buildRecipientList(), true),
      'Unexpected recipient.');
    $recipient = $roles[head($list)];
    $delivered[] = $recipient;
    checkLab(str_ends_with($message->getSubject(), $event['label']), 'Subject mismatch.');
    checkLab(str_contains($message->getBody(), $event['label']), 'Body mismatch.');
    $files = $message->getAttachments();
    checkLab(count($files) === 1 && $files[0]->getMimeType() === 'text/calendar' &&
      str_contains($files[0]->getData(), $event['label']), 'ICS mismatch.');
    if ($publishing) {
      checkLab($message->getStatus() === PhabricatorMailOutboundStatus::STATUS_QUEUE, 'Unqueued mail.');
    } else {
      checkLab($message->getStatus() === PhabricatorMailOutboundStatus::STATUS_SENT &&
        $message->getMailerKey() === 'u2-only', 'Gorge did not accept the notification.');
    }
    $report['events'][$audience][$recipient] = [
      'label' => $event['label'], 'attachment' => $files[0]->getFilename(),
      'sha256' => hash('sha256', $files[0]->getData()),
    ];
  }
  sort($delivered);
  checkLab(implode('', $delivered) === $audience, 'Notification audience mismatch.');
}
if (!$publishing) {
  echo json_encode($report, JSON_THROW_ON_ERROR)."\n";
}
