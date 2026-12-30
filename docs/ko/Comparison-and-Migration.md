# OwlMail × MailDev × MailCatcher × Mailpit: 기능, API 및 마이그레이션 가이드

[English](../en/Comparison-and-Migration.md) · [简体中文](../zh-CN/Comparison-and-Migration.md)

병렬 테스트에서는 OwlMail의 수신 커서와 `X-OwlMail-Run-ID`로 실행별 메일을 기다리고,
내용을 검증한 뒤 해당 실행의 메일만 삭제할 수 있습니다. 링크 검사는 URL에 접속하지 않고 호스트 이름을 대조합니다.
MailDev는 Node.js에 직접 내장할 수 있습니다. MailCatcher는 `catchmail`을, Mailpit은 POP3와 태그를 지원합니다.

**검토한 소스와 검토 날짜** · [버전 목록](../comparison-baselines.json)

- [OwlMail 0.17.1](../../VERSION) · 2026-12-30
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-30
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

[로컬에서 빌드한 OwlMail](../../tests/compat/maildev/source_id.py)과 [MailDev npm 패키지](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1)를 비교했습니다.
MailDev에서 수신 TLS 인증서와 개인 키 환경 변수를 처리하는 수정 [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500)은 릴리스 이후에 반영됐습니다.

두 프로젝트 모두 Streamable HTTP와 stdio로 MCP를 지원합니다.
OwlMail은 `wait_for_email`을 포함한 읽기 전용 도구 7개를 제공하며 `multiuser` 모드로 시작할 수 없습니다.
MailDev의 도구 5개에는 메일 삭제와 첨부 파일 다운로드가 포함됩니다.
HTTP에서는 `-mcp-extra-tools`로 도구 4개를 개별적으로 추가할 수 있습니다.
`-mcp-clients-file`로 Agent마다 별도의 Bearer 토큰과 허용 도구 목록을 지정합니다. 받은편지함은 공유합니다.

[MCP 비교 테스트](../../tests/compat/maildev/README.md#mcp-comparison)에서 상세 조회 시 메일을 읽음으로 바꾼 것은 MailDev stdio뿐입니다. HTTP 삭제 도구에 ID만 전달하면 MailDev는 메일을 삭제하고 OwlMail은 미리보기를 반환합니다.

`-maildev-rest-compat`를 켜면 소스상으로 HTTP 메서드와 경로 조합 16개가 대응합니다.
[두 서비스의 실행 결과](../../tests/compat/maildev/README.md)는 6개가 같았고 10개가 달랐습니다. `/api/email/:id`는 읽음으로 표시하고
`/api/v1/emails/:id`는 기존 상태를 유지합니다. Socket.IO 클라이언트는 표준 WebSocket으로 전환해야 합니다.
MailDev는 파일 순서대로, OwlMail은 `deny` 다음 `allow` 순서로 규칙을 적용합니다.
전달을 켜기 전에 수신자를 확인하세요. Mailpit 호환 API는 제공하지 않습니다.

전달 전에 [`owlmail check-relay-rules`](../en/Relay-Rule-Migration.md)로 수신자를 확인하세요.
30초 후 HTTP 500과 `X-OwlMail-Relay-Result: unconfirmed`가 반환되면 자동으로 재전송하지 말고
`Location`에서 작업을 확인하세요. `failed`인 경우 수신 서버 기록을 확인한 후 재시도하세요.
삭제 시 409와 `source_protected`가 반환되면 보호가 해제될 때까지 기다린 후 목록을 다시 확인하세요.

## MailDev에서 이전할 때 확인할 사항

[설정 참조](Configuration-Reference.md)에 있는 `MAILDEV_*` 별칭은 대응하는 `OWLMAIL_*` 환경 변수보다 우선합니다. 기존 환경 변수를 확인하고 [호환 기능을 켠 테스트 인스턴스](../../README.ko.md#maildev-또는-mailcatcher에서-이전하기)에서 두 API의 목록을 비교하세요.

```bash
curl --fail --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/email/summary
curl --fail --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/v1/emails/preview
```

- **목록**　호환 API의 `items`가 기본 API에서는 `previews`입니다. 테스트에서 개수와 순서는 일치했지만 빈 표시 이름과 타임스탬프의 소수 부분을 처리하는 방식이 달랐습니다.
- **첨부 파일**　이름이 같은 파일은 서버에서 생성한 파일 이름으로 구분합니다. HTML 이미지가 문서에 직접 포함되는지, 첨부 파일 경로를 참조하는지도 확인하세요.
- **전달**　응답이 늦어 호환 API가 HTTP 500을 반환한 후에도 전달 작업이 성공할 수 있습니다. 재시도하기 전에 작업 결과를 확인하세요. 기본 API는 작업을 접수하면 HTTP 202를 반환합니다.

[전체 경로 대응표(영어)](../en/Comparison-and-Migration.md#maildev-migration) · [비교 테스트 기록](../../tests/compat/maildev/expected.json)
