# OwlMail

OwlMail은 개발자, CI, AI 에이전트를 위한 자체 호스팅 이메일 테스트 및 전송 검증 플랫폼입니다.

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[빠른 시작](#빠른-시작-첫-메일-받기) · [접속 주소](#로컬-접속-주소) · [버전](#버전-선택) · [브라우저](#브라우저에서-메일-확인하기) · [CI 테스트](#ci에서-메일-수신-대기-검증-및-정리) · [AI와 MCP](#ai-에이전트와-mcp) · [MailDev에서 이전](#maildev-또는-mailcatcher에서-이전하기) · [설치](#설치와-기본-설정) · [문서](#문서와-피드백)

## 빠른 시작: 첫 메일 받기

Docker, Bash, SMTP를 지원하는 curl 7.71 이상을 준비하세요. 이 예제는 두 포트를 루프백에만 공개하며 로그인이 필요 없습니다.

### 1. OwlMail 시작하기

호스트의 `1025`번과 `1080`번 포트가 비어 있는지 확인하세요. 처음 실행할 때는 사용 중이지 않은 컨테이너 이름과 새 볼륨을 사용하세요.

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

컨테이너가 시작되면 메일을 보내기 전에 `/readyz`가 `HTTP 200`을 반환하는지 확인하세요.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. 테스트 메일 보내기

```bash
curl --url smtp://127.0.0.1:1025 --noproxy '*' --crlf --max-time 10 \
  --mail-from sender@example.test \
  --mail-rcpt developer@example.test \
  --upload-file - <<'MAIL'
From: sender@example.test
To: developer@example.test
Subject: Hello OwlMail
Content-Type: text/plain; charset=utf-8

Your test code is 123456.
MAIL
```

### 3. 받은 편지함 열기

[http://127.0.0.1:1080](http://127.0.0.1:1080)에서 **Hello OwlMail**을 선택하세요. `developer@example.test`로 보낸 메일에 `Your test code is 123456.`이 표시되면 성공입니다.

### 로컬 접속 주소

| 서비스 | 주소 | 빠른 시작 설정 |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS 꺼짐, 인증 없음(NO AUTH) |
| 웹 UI | [http://127.0.0.1:1080](http://127.0.0.1:1080) | 로그인 불필요 |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [페이지별 메일 목록](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [오프라인 YAML](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [기본적으로 비활성화](#ai-에이전트와-mcp) |
| 준비 상태 | [GET /readyz](http://127.0.0.1:1080/readyz) | 준비되면 HTTP 200 반환 |

**호스트에서 실행하는 앱**의 SMTP 호스트를 `127.0.0.1`로, 포트를 `1025`로 설정하세요. 이 로컬 테스트에서는 TLS와 인증을 끕니다.

**같은 Compose 네트워크**에서는 OwlMail 서비스 이름(예: `owlmail`)을 SMTP 호스트로 지정하고 포트는 `1025`를 유지하세요. 컨테이너 안의 `localhost`는 해당 컨테이너 자체를 가리킵니다.

**호스트에서 바이너리를 실행하기 전에** `docker stop owlmail`로 포트를 비우세요. 포트가 다시 비면 `docker start owlmail`로 컨테이너를 시작하고 `/readyz`를 확인하세요. 컨테이너를 다시 만들 때 `owlmail-data` 볼륨을 재사용하면 메일을 유지할 수 있습니다.

![OwlMail 받은 편지함과 메일 미리보기](.github/assets/preview.png)

[메일이 실시간으로 도착하는 모습 보기(GIF)](.github/assets/realtime.gif)

## 버전 선택

Linux amd64 또는 arm64에서 Docker로 직접 호스팅하거나 웹 UI가 내장된 [단일 Go 실행 파일](#바이너리-실행하기)을 사용할 수 있습니다.

| 빌드 또는 모드 | 사용 가능한 기능 |
|---|---|
| [0.17.0](docs/en/Release-0.17.0.md) | 빠른 시작은 `standalone` 모드를 사용합니다. SMTP 메일 수신, 브라우저에서 내용 확인, REST 또는 WebSocket을 통한 전송 검증을 지원합니다. MCP는 기본적으로 비활성화되어 있으며 활성화하면 읽기 전용 도구 7개를 제공합니다. |
| 0.17.0 · 선택적 HTTP 도구 | 인증을 사용하는 단독 실행 HTTP에서만 `-mcp-extra-tools`로 `get_attachment`, `check_email`, `mark_email_read`, `delete_email`을 개별적으로 활성화할 수 있습니다. 디렉터리를 읽는 stdio는 항상 읽기 전용 도구 7개만 제공합니다. |
| 다중 사용자 | 일반 바이너리와 컨테이너 이미지는 `-mode multiuser`로 시작하는 요청을 거부합니다. [격리된 후보 빌드](docs/en/Multiuser-Candidate.md)는 테스트 전용입니다. |

CI에서는 버전이나 이미지 다이제스트를 고정하세요. `main`은 개발 버전, `latest`는 최신 안정 버전을 가리킵니다. `0.17` 태그는 0.17.x가 프로젝트 전체의 최신 안정 버전일 때만 갱신됩니다. 배포 파일은 [Releases](https://github.com/soulteary/owlmail/releases)에서 확인하세요.

## OwlMail을 사용하는 이유

- **메일 확인.** HTML, 텍스트, 헤더, 원본, 첨부 파일을 볼 수 있습니다. 브라우저에서 제목, 본문, 링크의 호스트를 확인하거나 API로 첨부 파일 해시를 검증하세요.
- **비동기 전송 테스트.** 앱에서 메일을 보내기 전에 커서를 받아 두고, 해당 실행에서 보낸 메일을 기다린 뒤 그 메일만 정리할 수 있습니다.
- **코딩 에이전트 연동.** MCP로 메일을 검색하고 읽거나 수신을 기다릴 수 있습니다. OwlMail 자체에는 LLM이 필요 없습니다.
- **전달 결과 추적.** Webhook과 SMTP Relay의 시도 횟수, 결과, 실패 유형을 확인할 수 있습니다.
- **로컬 보관.** EML 복구와 격리를 지원합니다. 필요에 따라 SQLite 인덱스, S3 첨부 파일 저장소, Redis Streams, Prometheus 지표를 사용할 수 있습니다.

## 브라우저에서 메일 확인하기

- HTML, 텍스트, 헤더, 원본을 전환하며 첨부 파일과 본문에 삽입된 이미지를 확인합니다.
- 스크롤 위치를 유지하면서 휴대전화, 태블릿, 데스크톱에 맞춘 7가지 너비로 레이아웃을 미리 봅니다.
- 다크 모드, 검색, 조건별 필터, 일괄 읽음 처리와 삭제, ZIP 내보내기를 지원합니다.
- `Ctrl/Cmd + K` 또는 `?`로 명령 팔레트를 엽니다. `j/k` 또는 `↑/↓`로 이동하고 `/`로 검색하며 `r`로 새로 고칩니다.
- **Verify**에서 제목, 본문, 링크 호스트의 조건을 지정합니다. **Deliveries**를 직접 새로 고쳐 Relay와 Webhook 결과를 확인하고 재시도를 승인합니다.

제목과 일반 텍스트 본문(`text`)은 대소문자를 구분해 부분 문자열을 찾습니다. 링크 검사는 저장된 메일의 URL을 분석하며 해당 주소에 접속하지 않습니다. 추출한 6자리 숫자는 인증 코드 후보로, 실제로 유효한지는 별도로 확인해야 합니다. Verify와 Deliveries의 일부 항목은 영어로 표시될 수 있습니다.

HTML 미리보기는 격리된 iframe을 사용합니다. 외부 이미지, 글꼴, 스타일은 기본적으로 차단하며 선택한 메일에 한해 직접 불러올 수 있습니다.

REST로도 메일 목록을 조회할 수 있습니다.

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

`/api/v1`로 메일 상세 정보를 조회해도 읽음 상태는 바뀌지 않습니다.

## CI에서 메일 수신 대기, 검증 및 정리

[빠른 시작](#빠른-시작-첫-메일-받기)의 테스트 전용 인스턴스를 `1025`번과 `1080`번 포트에서 계속 실행하고 메일 전달 기능은 꺼 두세요.
이 README와 같은 리비전의 `examples/testing`이 포함된 저장소 루트에서 [Node.js 18 이상](examples/testing/javascript/run-check.mjs), [Python 3.10 이상](examples/testing/python/run_check.py), [Go 1.27.5 이상](examples/testing/go/)에 맞는 명령 **하나만** 실행하세요.

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

예제는 가입 메일 두 통을 직접 보냅니다. 실제 앱을 테스트하려면 2단계에서 실행 ID 헤더를 유지한 채 앱의 가입 절차를 실행하세요.

1. 메일을 보내기 전에 `GET /api/v1/emails/cursor`에서 받은 `cursor`를 저장합니다.
2. 같은 수신자에게 같은 제목의 메일 두 통을 보냅니다. 실행 A와 B의 `X-OwlMail-Run-ID` 헤더는 서로 다르게 지정합니다.
3. `POST /api/v1/emails/wait`를 호출할 때 커서를 `after`에 넣고 `run_id`와 SMTP 봉투 수신자 주소인 `recipient`를 지정합니다. `timed_out`과 반환된 메일을 확인합니다.
4. `POST /api/v1/emails/:id/check`로 제목, 본문, `attachment_count: 0`을 검증하고 `passed: true`인지 확인합니다. 파일이 있다면 [첨부 파일 검사 예제](docs/en/Testing-Recipes.md#attachment-delivery)를 참고하세요.
5. `DELETE /api/v1/test-runs/:runID/emails`로 A의 메일을 지운 뒤 B의 메일이 남아 있는지 확인하고 B도 정리합니다. 매번 `deleted`, `failed`, `more_possible`을 확인합니다.

출력에 `PASS`가 있는지 확인하세요. 일부만 도착한 채로 대기 시간이 끝나거나 검증에 실패해도 HTTP 200을 반환할 수 있습니다. [예제](examples/testing/README.md)는 두 상황을 모두 테스트합니다. 실행 ID는 메일을 분류하며 접근 권한을 제한하지 않습니다.

[GitHub Actions](docs/en/CI-Quickstart.md) · [통합 테스트](docs/en/Integration-Testing.md) · [대기 및 정리 규칙](docs/en/Delivery-Waits-and-Test-Runs.md) · [MCP 에이전트 예제](examples/testing/mcp/README.md)

## AI 에이전트와 MCP

에이전트는 가입 메일이 도착했는지 확인하고, 비밀번호 재설정 링크를 열지 않고도 호스트를 검사하거나 6자리 숫자를 인증 코드 후보로 추출할 수 있습니다. 링크나 코드를 로그에 남기지 말고 결과만 보고하도록 지시하세요.

OwlMail **0.17.0**에서는 HTTP MCP가 기본적으로 비활성화되어 있습니다. 활성화하면 읽기 전용 도구 7개를 사용할 수 있습니다. 단독 실행 모드에서 HTTP 인증을 설정하면 도구 4개를 추가로 선택해 활성화할 수 있습니다.

| 작업 | 기본 도구 | 선택적 HTTP 도구 | 예시 |
|---|---|---|---|
| 조회 | `list_emails`, `search_emails`, `get_latest_email` | — | 수신자로 메일을 찾거나 최근 도착한 메일을 확인합니다. |
| 읽기 | `get_email`, `get_email_source`, `list_attachments` | — | 메타데이터에서 청구서 파일 이름, MIME 유형, SHA-256을 확인합니다. |
| 대기 | `wait_for_email` | — | 가입 전에 목록이나 검색 결과에서 커서를 얻어 `after`에 넣습니다. 정확한 `recipient`를 지정하고 필요하면 `run_id`도 전달합니다. |
| 검증 | — | `check_email`, `get_attachment` | 본문, 링크 호스트, 첨부 파일 조건의 결과를 `passed`로 확인합니다. 파일 내용은 `generated_file_name`으로 가져옵니다. |
| 변경 | — | `mark_email_read`, `delete_email` | 사용자가 직접 선택하고 변경을 승인한 메일만 처리합니다. |

**Streamable HTTP**로 연결하려면 빠른 시작 컨테이너를 중지해 1025번과 1080번 포트를 비우세요. 셸에서 `OWLMAIL_WEB_PASSWORD`에 비어 있지 않은 값을 설정하고 [바이너리](#바이너리-실행하기)를 시작하세요. 기본 인증으로 사용자 이름 `agent`와 이 비밀번호를 사용해 `http://127.0.0.1:1080/mcp`에 연결합니다. 같은 자격 증명으로 REST에 접근할 수도 있습니다.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

로컬 `./mail`은 Docker 볼륨과 별도입니다. 다른 터미널에서 2단계를 반복해 **Hello OwlMail**을 보내세요.

**[로컬 stdio](docs/en/AI-Agent-Testing.md#stdio)**를 쓰려면 클라이언트에서 기존 EML 디렉터리를 지정해 `./owlmail mcp-stdio -mail-directory /path/to/mail`을 실행하세요. 저장이 완료된 파일을 검색하며 항상 읽기 전용 도구 7개만 제공합니다. 커서는 발급받은 프로세스에서 사용하세요.

**[선택적 HTTP 도구](docs/en/MCP-Reference.md#optional-http-tools)**는 인증을 사용하는 단독 실행 HTTP에서 개별적으로 활성화합니다. 웹과 MCP 양쪽 모두에서 Origin 검사를 유지하세요. 클라이언트별 설정이 없으면 모든 클라이언트가 같은 도구를 사용합니다. 두 검증 도구는 읽음 상태를 바꾸지 않습니다. `get_attachment`를 꺼도 MIME 원본에 첨부 파일이 포함될 수 있습니다.

`-mcp-clients-file`로 HTTP 에이전트마다 별도의 Bearer 토큰과 도구를 지정하세요. `/mcp`만 Basic 인증에서 Bearer 인증으로 바뀝니다. 메일함은 계속 공유됩니다.

메일 내용은 신뢰할 수 없는 데이터로 다루세요. `delete_email`은 기본적으로 삭제 대상을 미리 보여 줍니다. 클라이언트는 대상 ID를 사용자에게 보여 주고 승인을 받은 후에만 같은 ID에 `dry_run: false`를 보내야 합니다.

[에이전트 설정](docs/en/AI-Agent-Testing.md) · [MCP 참조](docs/en/MCP-Reference.md) · [실행 가능한 에이전트 테스트](examples/testing/mcp/README.md)

## MailDev 또는 MailCatcher에서 이전하기

**SMTP만 사용하는 경우** 앱이 [빠른 시작의 메일함](#로컬-접속-주소)인 `127.0.0.1:1025`에 연결하도록 설정하세요. 같은 Compose 네트워크에서는 `owlmail:1025`처럼 서비스 이름을 쓰세요. 로컬 예제는 TLS나 로그인을 사용하지 않습니다. SMTP를 암호화하려면 STARTTLS 또는 암시적 TLS에 맞는 리스너를 선택하세요.

**기존 MailDev REST 클라이언트**를 위한 호환 기능은 기본적으로 꺼져 있습니다. OwlMail을 `-maildev-rest-compat`로 시작하거나 Docker 컨테이너를 만들 때 이미지 이름 앞에 `-e OWLMAIL_MAILDEV_REST_COMPAT=true`를 추가하세요. 두 서비스를 함께 테스트하려면 비어 있는 호스트 포트와 별도 메일함 볼륨을 사용하세요.

클라이언트의 접속 주소를 OwlMail의 웹 주소로 바꾸고 `/api/email` 경로는 유지하세요. 메일함을 요청할 때는 설정된 웹 자격 증명을 사용하세요. 빠른 시작 포트에서 다음 명령을 실행하면 호환 기능을 켠 경우 `true`를, 기본 인스턴스에서는 HTTP 404를 반환합니다.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| MailDev 3.0.1 연동 방식 | OwlMail 0.17.0 기본 API로 이전 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails`는 페이지 단위의 객체를 반환합니다. `skip` 대신 `offset`을 사용하세요. |
| `GET /api/email/:id`는 읽음 처리 | `GET /api/v1/emails/:id`는 읽음 상태를 유지합니다. 읽음 처리는 `PATCH /api/v1/emails/:id/read`를 사용하세요. |
| Node.js API 또는 Socket.IO | OwlMail을 별도 프로세스로 실행합니다. 요청에는 REST를, 실시간 이벤트에는 `/api/v1/ws`의 WebSocket을 사용합니다. |
| MCP | 도구 이름과 인수를 다시 매핑하세요. [기본 도구 7개](docs/en/MCP-Reference.md)는 읽기 전용입니다. HTTP 확장 도구 4개에는 삭제 미리보기가 포함됩니다. |

자동 전달을 켜기 전에 `owlmail check-relay-rules`로 [수신자 예시를 비교](docs/en/Relay-Rule-Migration.md)하세요. 차이가 있으면 종료 코드는 1입니다. 시간 초과 시 재시도 전에 작업을 확인하세요. 대기 중인 전달 작업은 삭제를 막을 수 있습니다.

[MailDev REST 호환성 테스트 16개](tests/compat/maildev/README.md) 중 6개가 일치하고 10개에서 차이가 났습니다. [이전 가이드](docs/ko/Comparison-and-Migration.md)에서 응답 필드와 전달 동작의 차이를 확인하세요.

**MailCatcher**의 일부 `/messages` 경로는 `-mailcatcher-rest-compat`로 활성화하세요. 실시간 이벤트는 별도로 조정해야 합니다.

## 메일 이벤트 자동화와 실제 메일함으로 전달

- **Webhooks** `/webhooks`에서 설정을 내보내고 `-webhook-config`를 지정해 다시 시작하세요. 이 페이지는 실행 중인 서비스의 설정을 변경하지 않습니다. [필터, 서명과 재시도](docs/en/Webhook-Forwarding.md)를 참고하거나 [Compose 예제](examples/webhooks/soulteary-webhook/README.md)를 실행해 보세요.

- **SMTP Relay** 전달 전에 수신자와 [발신 TLS 설정](docs/en/Operations.md#outgoing-relay-tls-and-deadlines)을 선택하세요. 각 비동기 작업이 완료될 때까지 상태를 확인하세요. [복구](docs/en/Operations.md#upgrading-to-0160-durable-relay) 과정에서 같은 메일이 다시 전송될 수 있습니다.

## 설치와 기본 설정

### 바이너리 실행하기

먼저 1025번과 1080번 포트를 비우고 다음 방법 중 하나를 선택하세요. [릴리스 바이너리](https://github.com/soulteary/owlmail/releases)를 다운로드해 이름을 `owlmail`로 바꾸고 Unix에서는 `chmod +x owlmail`을 실행하세요. `./owlmail -mail-directory ./mail`로 시작합니다. 실행에는 Go, Node.js, Bun이 필요하지 않습니다.

소스에서 설치하거나 빌드하려면 Go 1.27.5 이상이 필요합니다. 0.17.0을 설치할 때는 Go 바이너리 디렉터리를 `PATH`에 추가하고 `./owlmail` 대신 `owlmail`을 사용하세요. `go install`로 설치하면 `dev`로 표시될 수 있습니다. `go version -m "$(command -v owlmail)"` 명령으로 모듈 버전을 확인하세요.

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.0
owlmail -mail-directory ./mail
```

이 README가 포함된 소스가 이미 있다면 복제 단계를 건너뛰세요. 원격 저장소의 `main`을 사용하려면 빈 디렉터리에서 다음 명령을 실행하세요.

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

저장소 루트에서 빌드하세요. `main`은 변경될 수 있으므로 선택 도구를 쓰기 전에 `./owlmail -h`에 `-mcp-extra-tools`가 있는지 확인하세요.

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### 설정 파일 사용하기

[YAML 설정 예제](docs/ko/Operations.md)나 [JSON 예제](docs/en/Operations.md#layered-configuration-files)로 시작하세요. 기본값, 인수, 환경 변수는 [설정 참조](docs/ko/Configuration-Reference.md)에서 확인할 수 있습니다.

### 진단과 상태 확인

기본 설정에서 `doctor`는 오프라인으로 설정을 검사합니다. 서비스를 시작한 뒤 다른 터미널에서 `healthcheck`로 실행 상태를 확인하고 `--ready`를 추가해 요청을 받을 준비가 되었는지 확인하세요.

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## 사용 범위와 배포 시 주의 사항

신뢰할 수 있는 개발 또는 CI 네트워크에서 사용하고 메일 디렉터리마다 하나의 프로세스만 쓰도록 설정하세요. 인증, HTTPS, 네트워크 접근 제어로 메일 전체를 보호하세요. [스토리지, Docker, 리버스 프록시](docs/en/Operations.md)와 [보안 모델](docs/en/Security-Model.md)을 참고하세요.

## 문서와 피드백

- [문서](docs/ko/README.md) · [API와 OpenAPI](docs/en/API-Reference.md) · [Sendmail CLI](docs/ko/Sendmail.md) · [아키텍처](docs/en/Architecture.md)
- [0.17.0 릴리스 노트](docs/en/Release-0.17.0.md) · [이전 릴리스 0.16.0](docs/en/Release-0.16.0.md) · [변경 기록](CHANGELOG.md)
- [기여 가이드](.github/CONTRIBUTING.ko.md) · [문제 재현 방법과 함께 신고하기](https://github.com/soulteary/owlmail/issues) · [보안 문제 비공개 신고](.github/SECURITY.ko.md)

## 라이선스와 감사의 말

[MIT](LICENSE). [MailDev](https://github.com/maildev/maildev)에서 영감을 받았습니다. Go SMTP, MIME, Fiber, WebSocket 프로젝트에 감사드립니다.
