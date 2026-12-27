"""Offline checks of the local T16.2 personal API observer using SIM-01 data."""
from io import BytesIO
import json
import sqlite3
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import context19
from history_mock import A, B
from lab import Failure
import notifications_mock as model
import personal_notifications as api


class PersonalTests(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(model.SCHEMA)
        routes = {addr: user for user, addr in model.ADDRESSES.items()}
        model._publish(db, "E", "pre", routes)
        model._login(db, "explicit-history", routes, {})
        model._publish(db, "E", "post", routes)
        model._control(db, "E", routes)
        self.raw = {row["id"]: row["raw"] for row in db.execute("SELECT id,raw FROM inbox")}
        self.ids = {ref: "private-" + str(i) for i, ref in enumerate(self.raw)}
        self.addresses = {A: "a2@example.test", B: "a@example.test"}
        self.tokens = {A: "first-private", B: "second-private"}
        self.labels = api._fixtures(self.ids, self.raw, self.tokens)

    def test_wrong_alias_or_cursor_cannot_start_check(self):
        client = Mock()
        with self.assertRaises(Failure):
            api.cursors(client, model.ADDRESSES)
        client.get.assert_not_called()
        client.get.side_effect = [dict(cursor=self.tokens[u]) for u in (A, B)]
        self.assertEqual(api.cursors(client, self.addresses), self.tokens)
        with self.assertRaises(Failure):
            api._fixtures(self.ids, self.raw, {A: self.tokens[B], B: self.tokens[B]})

    def test_pre_login_and_control_copies_are_also_required(self):
        for key in ("SIM-Copy-E-pre-A-A", api.SHARED[A], api.CONTROL[A]):
            with self.subTest(ref=key), self.assertRaises(Failure):
                api._fixtures(self.ids, dict(self.raw, **{key: b"changed"}), self.tokens)
        with self.assertRaises(Failure):
            api._fixtures(dict(self.ids, **{api.SHARED[A]: self.ids[api.SHARED[B]]}), self.raw, self.tokens)

    def test_wait_uses_envelope_and_reports_only_the_matching_copy(self):
        client = Mock()

        def reply(method, path, *, body, status, user, alias):
            self.assertEqual((method, path, user, alias), ("POST", "/emails/wait", "a", "a2"))
            self.assertEqual(body["run_id"], "SIM-Control-E")
            self.assertIn(body["recipient"], self.addresses.values())
            if body["after"] == self.tokens[B]:
                self.assertEqual(status, 400)
                return '{"code":"INVALID_REQUEST"}'
            expected = body["recipient"] == self.addresses[A]
            return json.dumps(dict(timed_out=not expected,
                                   emails=[dict(id=self.ids[api.CONTROL[A]])] if expected else []))

        client.http.side_effect = reply
        api._wait(client, A, B, self.ids, self.addresses, self.tokens)
        self.assertEqual(client.http.call_count, 3)
        client.http.side_effect = [json.dumps(dict(timed_out=False, emails=[dict(id=self.ids[api.CONTROL[B]])]))]
        with self.assertRaises(Failure):
            api._wait(client, A, B, self.ids, self.addresses, self.tokens)

    def test_check_calendar_bytes_and_original_source(self):
        ref, event = api.SHARED[A], "SIM-Event-E-post-AB"
        wire, key = self.raw[ref], self.ids[ref]
        html = "<p>Agenda " + event + "</p>"
        ics = model._calendar(event)
        part = dict(fileName=event + ".ics", contentType="text/calendar", size=len(ics), generatedFileName="file.ics")
        client = Mock()
        client.get.return_value = dict(id=key, text="Agenda " + event, subject=event, read=False, html=html,
                                       envelope=dict(to=[self.addresses[A]]), attachments=[part])
        responses = [html.encode(), wire, wire, ics]
        client.http.side_effect = responses + [b'{"code":"EMAIL_NOT_FOUND"}']
        result = api._download(client, A, key, event, wire, self.addresses[A], other=B)
        self.assertEqual(result, dict(copy_sha256=model._digest(wire), ics_sha256=model._digest(ics)))
        self.assertEqual(client.http.call_args.kwargs, dict(user="b", alias="a", id=key, filename="file.ics", status=404))
        for index in range(len(responses)):
            changed = responses.copy()
            changed[index] += b"!"
            client.http.side_effect = changed
            with self.subTest(index=index), self.assertRaises(Failure):
                api._download(client, A, key, event, wire, self.addresses[A])

    def test_zip_requires_each_owned_file_and_its_bytes(self):
        client = Mock()

        def archive(refs, change=None):
            buf = BytesIO()
            with ZipFile(buf, "w") as files:
                for ref in refs:
                    files.writestr(self.ids[ref] + ".eml", b"changed" if ref == change else self.raw[ref])
            return buf.getvalue()

        own = api.PERSONAL[A]
        client.http.return_value = archive(own)
        self.assertEqual(api._export(client, A, self.ids, self.raw), 3)
        for data in (archive(own[:-1]), archive((*own, api.CONTROL[B])), archive(own, api.SHARED[A])):
            client.http.return_value = data
            with self.assertRaises(Failure):
                api._export(client, A, self.ids, self.raw)

    def test_mixed_batch_is_checked_before_next_request(self):
        client = Mock()
        client.http.return_value = b'{"code":"EMAIL_NOT_FOUND"}'
        with patch.object(api, "_views", side_effect=Failure("partial")) as views, \
             self.assertRaisesRegex(Failure, "partial"):
            api._isolation(client, A, B, self.ids, self.labels)
        views.assert_called_once()
        self.assertEqual(client.http.call_args.args, ("PATCH", "/emails/batch/read"))
        self.assertEqual(client.http.call_args.kwargs["body"], dict(ids=[self.ids[api.SHARED[u]] for u in (A, B)]))

    def test_read_and_cleanup_require_unchanged_second_box(self):
        client = Mock()

        def get(path, *, user, alias):
            subject = A if user == "a" else B
            rows = [dict(id=self.ids[ref], subject=self.labels[ref], read=ref == api.SHARED[A])
                    for ref in api.PERSONAL[subject]]
            if path == "/emails/stats":
                n = int(subject == A)
                return dict(total=3, read=n, unread=3 - n)
            return dict(total=3, emails=rows, previews=rows)

        client.get.side_effect = get
        self.assertEqual(api._views(client, self.ids, self.labels, seen=(api.SHARED[A],), read_counts=True),
                         {A: 1, B: 0})
        for args in (dict(seen=(api.SHARED[A], api.SHARED[B])), dict(removed=(api.SHARED[A], api.CONTROL[A]))):
            with self.assertRaises(Failure):
                api._views(client, self.ids, self.labels, **args)
