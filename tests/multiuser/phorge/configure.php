<?php
// Called once in the fresh lab. Neither secret is a CLI option or image layer.
$token = trim(stream_get_contents(STDIN));
$pass = trim(file_get_contents('/secret/sql'));
if (strlen($token) < 16 || strlen($pass) < 30) {
  throw new RuntimeException('Missing private lab settings.');
}
$config = [
  'mysql.host' => 'phorge-db',
  'mysql.user' => 'root',
  'mysql.pass' => $pass,
  'gorge.file.uri' => 'http://127.0.0.1:8100',
  'gorge.file.token' => trim(file_get_contents('/tmp/file-token')),
  'phabricator.base-uri' => 'http://phorge.example.test/',
  'phabricator.show-prototypes' => true,  // Calendar is a prototype at this revision.
  'metamta.default-address' => 'calendar@example.test',
  'metamta.one-mail-per-recipient' => true,
  'metamta.gorge-delivery-mode' => 'legacy',
  'gorge.mailer.exclusive' => true,
  'cluster.mailers' => [[
    'key' => 'u2-only',
    'type' => 'gorge',
    'inbound' => false,
    'media' => ['email'],
    'options' => [
      'uri' => 'http://gorge:7080',
      'token' => $token,
      'timeout' => 10,
      'supports-message-id' => true,
    ],
  ]],
];
umask(0077);
$file = fopen('conf/local/local.json', 'x');
fwrite($file, json_encode($config, JSON_THROW_ON_ERROR));
fclose($file);
