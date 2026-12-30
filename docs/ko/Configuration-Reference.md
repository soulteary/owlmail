# OwlMail 설정 참조

[한국어로 시작하기](../../README.ko.md) · [English](../en/Configuration-Reference.md) · [日本語](../ja/Configuration-Reference.md)

[0.17.1](../en/Release-0.17.1.md)의 단독 실행을 기준으로 정리했습니다. 선택적 MCP 도구와 실험용 설정은 별도 표에 있습니다. 기본값 열의 `-`는 값이 지정되지 않았다는 뜻입니다.

## 설정 우선순위

명령줄 인수, 표에 있는 MailDev 환경 변수, OwlMail 환경 변수, 설정 파일, 기본값 순으로 적용합니다. YAML이나 JSON의 키는 명령줄 인수에서 맨 앞의 `-`를 뺀 이름입니다. [설정 예제와 인증 방법](Operations.md)도 참고하세요.

`-smtp 0`과 `-web 0`을 지정하면 운영체제가 포트를 할당합니다. `-smtps-port 0`은 SMTPS를 비활성화합니다. [실제 주소와 서비스 상태 확인 방법](../en/Operations.md#os-selected-ports-for-parallel-tests)을 참고하세요.

## 단독 실행 인수와 환경 변수

| 인수 | 환경 변수 | 기본값 | 설명 |
|---|---|---|---|
| `-smtp` | `MAILDEV_SMTP_PORT` / `OWLMAIL_SMTP_PORT` | 1025 | SMTP 수신 포트. `0`이면 운영체제가 할당합니다 |
| `-ip` | `MAILDEV_IP` / `OWLMAIL_SMTP_HOST` | localhost | SMTP 수신 주소 |
| `-smtp-max-message-mb` | `OWLMAIL_SMTP_MAX_MESSAGE_MB` | 100 | 수신 메시지 최대 크기(MiB) |
| `-smtp-max-concurrency` | `OWLMAIL_SMTP_MAX_CONCURRENCY` | 8 | SMTP, STARTTLS, SMTPS 전체에서 프로세스별 동시 DATA 트랜잭션 수. `0`은 무제한. 한도 도달 시 재시도 가능한 `451 4.3.2` 반환 |
| `-smtp-read-timeout` | `OWLMAIL_SMTP_READ_TIMEOUT` | 10s | SMTP 명령 및 DATA 읽기 제한 시간 |
| `-smtp-write-timeout` | `OWLMAIL_SMTP_WRITE_TIMEOUT` | 10s | SMTP 응답 쓰기 제한 시간 |
| `-smtp-max-recipients` | `OWLMAIL_SMTP_MAX_RECIPIENTS` | 50 | 메시지당 최대 수신자 수 |
| `-disable-web` | `OWLMAIL_DISABLE_WEB` | false | HTTP 리스너 없이 SMTP만 실행 |
| `-web` | `MAILDEV_WEB_PORT` / `OWLMAIL_WEB_PORT` | 1080 | 웹 UI와 API 수신 포트. `0`이면 운영체제가 할당합니다 |
| `-web-ip` | `MAILDEV_WEB_IP` / `OWLMAIL_WEB_HOST` | localhost | 웹 UI와 API 수신 주소 |
| `-web-external-url` | `OWLMAIL_WEB_EXTERNAL_URL` | - | 생성된 이메일 딥 링크에 사용할 브라우저 공개 HTTP(S) origin. 프록시 하위 경로는 `-base-pathname`으로 별도 설정 |
| `-web-allowed-origins` | `OWLMAIL_WEB_ALLOWED_ORIGINS` | - | OwlMail 자체 출처 외에 웹 UI와 REST API에서 허용하는 브라우저 출처. `*`는 출처 검증을 끕니다 |
| `-base-pathname` | `MAILDEV_BASE_PATHNAME` / `OWLMAIL_BASE_PATHNAME` | - | `/owlmail` 같은 URL 경로 접두사. 기본값은 루트 경로 |
| `-maildev-rest-compat` | `OWLMAIL_MAILDEV_REST_COMPAT` | false | MailDev 호환 REST API(`/api`) 사용. Socket.IO는 지원하지 않음 |
| `-metrics-enabled` | `OWLMAIL_METRICS_ENABLED` | false | 기본 경로를 따르는 `/metrics`에서 Prometheus 메트릭을 노출하며 Web Basic Auth 설정 시 동일하게 보호 |
| `-mcp-enabled` | `OWLMAIL_MCP_ENABLED` | false | `/mcp`에서 MCP Streamable HTTP를 활성화합니다. 기본값은 읽기 전용입니다. |
| `-mcp-session-timeout` | `OWLMAIL_MCP_SESSION_TIMEOUT` | 30m | 이전 프로토콜의 유휴 세션 만료 시간. 메일 대기 시간의 상한으로도 적용됩니다 |
| `-mcp-shutdown-timeout` | `OWLMAIL_MCP_SHUTDOWN_TIMEOUT` | 5s | 종료 시 MCP 세션 정리 제한 시간 |
| `-mcp-allowed-origins` | `OWLMAIL_MCP_ALLOWED_ORIGINS` | - | OwlMail 자체 출처 외에 `/mcp`에서 허용하는 브라우저 출처. `*`는 출처 검증을 끕니다 |
| `-mail-directory` | `MAILDEV_MAIL_DIRECTORY` / `OWLMAIL_MAIL_DIR` | - | 메일을 저장할 디렉터리 |
| `-mail-retention-days` | `OWLMAIL_MAIL_RETENTION_DAYS` | 0 | 메일 보관 일수. `0`은 무제한입니다. |
| `-mail-max-messages` | `OWLMAIL_MAIL_MAX_MESSAGES` | 0 | 최대 저장 메일 수. `0`은 무제한입니다. |
| `-mail-max-disk-mb` | `OWLMAIL_MAIL_MAX_DISK_MB` | 0 | 최대 저장 용량(MiB). `0`은 무제한입니다. |
| `-mail-cleanup-interval` | `OWLMAIL_MAIL_CLEANUP_INTERVAL` | 1h | 보관 기한과 용량 제한에 따른 메일 정리 주기 |
| `-mail-index-path` | `OWLMAIL_MAIL_INDEX_PATH` | - | 재구축 가능한 SQLite 사서함 쿼리 인덱스의 선택 경로이며 EML 파일이 계속 원본 데이터 |
| `-s3-enabled` | `OWLMAIL_S3_ENABLED` | false | 디코딩된 첨부 파일을 S3 호환 스토리지에 저장 |
| `-s3-endpoint` | `OWLMAIL_S3_ENDPOINT` | - | 사용자 지정 S3 엔드포인트. 비우면 AWS S3 사용 |
| `-s3-region` | `OWLMAIL_S3_REGION` | us-east-1 | S3 리전 |
| `-s3-bucket` | `OWLMAIL_S3_BUCKET` | - | 첨부 파일용 기존 버킷 |
| `-s3-prefix` | `OWLMAIL_S3_PREFIX` | owlmail/attachments | 객체 키 접두사 |
| `-s3-access-key` | `OWLMAIL_S3_ACCESS_KEY` | - | 선택적 정적 액세스 키 |
| `-s3-secret-key` | `OWLMAIL_S3_SECRET_KEY` | - | 선택적 정적 시크릿 키 |
| `-s3-session-token` | `OWLMAIL_S3_SESSION_TOKEN` | - | 선택적 세션 토큰 |
| `-s3-use-path-style` | `OWLMAIL_S3_USE_PATH_STYLE` | false | 경로 스타일 버킷 주소 사용 |
| `-s3-startup-check` | `OWLMAIL_S3_STARTUP_CHECK` | false | 최초 읽기 전용 S3 버킷 확인 실패 시 시작 중단 |
| `-s3-health-check-interval` | `OWLMAIL_S3_HEALTH_CHECK_INTERVAL` | 30s | 백그라운드 S3 readiness 확인 간격 |
| `-s3-health-check-timeout` | `OWLMAIL_S3_HEALTH_CHECK_TIMEOUT` | 5s | 각 S3 readiness 확인 제한 시간 |
| `-web-user` | `MAILDEV_WEB_USER` / `OWLMAIL_WEB_USER` | - | HTTP 기본 인증 사용자 이름 |
| `-web-password` | `MAILDEV_WEB_PASS` / `OWLMAIL_WEB_PASSWORD` | - | HTTP 기본 인증 비밀번호 |
| `-https` | `MAILDEV_HTTPS` / `OWLMAIL_HTTPS_ENABLED` | false | HTTPS 사용 |
| `-https-cert` | `MAILDEV_HTTPS_CERT` / `OWLMAIL_HTTPS_CERT` | - | HTTPS 인증서 파일 |
| `-https-key` | `MAILDEV_HTTPS_KEY` / `OWLMAIL_HTTPS_KEY` | - | HTTPS 개인 키 파일 |
| `-outgoing-host` | `MAILDEV_OUTGOING_HOST` / `OWLMAIL_OUTGOING_HOST` | - | 발신 SMTP 서버 호스트 이름 |
| `-outgoing-port` | `MAILDEV_OUTGOING_PORT` / `OWLMAIL_OUTGOING_PORT` | 587 | 발신 SMTP 서버 포트 |
| `-outgoing-user` | `MAILDEV_OUTGOING_USER` / `OWLMAIL_OUTGOING_USER` | - | 발신 SMTP 서버 인증 사용자 이름 |
| `-outgoing-pass` | `MAILDEV_OUTGOING_PASS` / `OWLMAIL_OUTGOING_PASSWORD` | - | 발신 SMTP 서버 인증 비밀번호 |
| `-outgoing-secure` | `MAILDEV_OUTGOING_SECURE` / `OWLMAIL_OUTGOING_SECURE` | false | MailDev와 호환되는 암시적 TLS(SMTPS) 설정 별칭 |
| `-outgoing-tls-mode` | `OWLMAIL_OUTGOING_TLS_MODE` | - | 기본값은 `plain`. STARTTLS를 강제하려면 `starttls`, 암시적 TLS는 `smtps` |
| `-outgoing-insecure-skip-verify` | `OWLMAIL_OUTGOING_INSECURE_SKIP_VERIFY` | false | 인증서/호스트 이름 검증 비활성화(위험) |
| `-outgoing-connect-timeout` | `OWLMAIL_OUTGOING_CONNECT_TIMEOUT` | 10s | 연결/인사 제한 시간 |
| `-outgoing-tls-handshake-timeout` | `OWLMAIL_OUTGOING_TLS_HANDSHAKE_TIMEOUT` | 10s | TLS 핸드셰이크 제한 시간 |
| `-outgoing-auth-timeout` | `OWLMAIL_OUTGOING_AUTH_TIMEOUT` | 10s | AUTH 제한 시간 |
| `-outgoing-envelope-timeout` | `OWLMAIL_OUTGOING_ENVELOPE_TIMEOUT` | 10s | MAIL/RCPT 제한 시간 |
| `-outgoing-data-timeout` | `OWLMAIL_OUTGOING_DATA_TIMEOUT` | 30s | DATA 제한 시간 |
| `-outgoing-quit-timeout` | `OWLMAIL_OUTGOING_QUIT_TIMEOUT` | 5s | QUIT 제한 시간 |
| `-auto-relay` | `MAILDEV_AUTO_RELAY` / `OWLMAIL_AUTO_RELAY` | false | SMTP 자동 전달 사용 |
| `-auto-relay-addr` | `MAILDEV_AUTO_RELAY_ADDR` / `OWLMAIL_AUTO_RELAY_ADDR` | - | 자동 전달 대상 이메일 주소 |
| `-auto-relay-rules` | `MAILDEV_AUTO_RELAY_RULES` / `OWLMAIL_AUTO_RELAY_RULES` | - | 자동 전달 규칙을 담은 JSON 파일 |
| `-webhook-config` | `OWLMAIL_WEBHOOK_CONFIG` | - | Webhook 전달 설정이 담긴 JSON 파일 |
| `-webhook-max-concurrency` | `OWLMAIL_WEBHOOK_MAX_CONCURRENCY` | 8 | 동시 Webhook 전달 수. `0`은 제한 없음 |
| `-webhook-redis-url` | `OWLMAIL_WEBHOOK_REDIS_URL` | - | Webhook 전달 작업을 저장할 Redis URL |
| `-webhook-redis-prefix` | `OWLMAIL_WEBHOOK_REDIS_PREFIX` | owlmail:webhooks | Redis Streams 키 접두사 |
| `-webhook-shutdown-timeout` | `OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT` | 15s | 종료 시 Webhook 전달 완료를 기다리는 시간 |
| `-smtp-user` | `MAILDEV_INCOMING_USER` / `OWLMAIL_SMTP_USER` | - | 인바운드 SMTP 사용자 이름. 비밀번호와 함께 설정하면 AUTH 필수 |
| `-smtp-password` | `MAILDEV_INCOMING_PASS` / `OWLMAIL_SMTP_PASSWORD` | - | 인바운드 SMTP 비밀번호. 사용자 이름과 함께 설정하면 AUTH 필수 |
| `-smtp-auth-require-tls` | `OWLMAIL_SMTP_AUTH_REQUIRE_TLS` | false | TLS 전 PLAIN/LOGIN 거부. SMTP TLS 활성화 필요 |
| `-tls` | `MAILDEV_INCOMING_SECURE` / `OWLMAIL_TLS_ENABLED` | false | SMTP에 STARTTLS를 사용하며 설정에 따라 SMTPS도 시작합니다 |
| `-tls-cert` | `MAILDEV_INCOMING_CERT` / `OWLMAIL_TLS_CERT` | - | SMTP TLS 인증서 파일 |
| `-tls-key` | `MAILDEV_INCOMING_KEY` / `OWLMAIL_TLS_KEY` | - | SMTP TLS 개인 키 파일 |
| `-smtps-port` | `OWLMAIL_SMTPS_PORT` | 465 | TLS 활성화 시 암시적 TLS(SMTPS) 리스너 포트. `0`이면 SMTPS 리스너를 시작하지 않음 |
| `-log-level` | `MAILDEV_VERBOSE` / `MAILDEV_SILENT` / `OWLMAIL_LOG_LEVEL` | normal | 로그 출력 수준 |
| `-mailcatcher-rest-compat` | `OWLMAIL_MAILCATCHER_REST_COMPAT` | false | 선택적 MailCatcher REST 호환 API 활성화 |
| `-config` | `OWLMAIL_CONFIG_FILE` | - | 시작 시 YAML 또는 JSON 파일 로드. CLI와 환경 변수가 우선 |
| `-listen-info-file` | `OWLMAIL_LISTEN_INFO_FILE` | - | 실제 수신 주소를 비공개 JSON 파일에 원자적으로 기록합니다. 인스턴스마다 다른 경로를 지정하세요. |
| `-log-format` | `OWLMAIL_LOG_FORMAT` | console | 로그 출력 형식은 `console` 또는 `json` |
| `-use-uuid-for-email-id` | `OWLMAIL_USE_UUID_FOR_EMAIL_ID` | false | 새 메일 ID에 기본값인 무작위 문자열 8자 대신 UUID 사용 |

## 웹 인증과 리버스 프록시

| 설정된 값 | 실제 자격 증명 |
|---|---|
| 둘 다 없음 | 인증 비활성화 |
| 사용자 이름만 | 지정한 사용자 이름과 암호학적으로 안전한 32자 임시 비밀번호. 시작할 때 stderr에 한 번 출력됩니다 |
| 비밀번호만 | 사용자 이름 `admin`과 지정한 비밀번호 |
| 둘 다 | 지정한 사용자 이름과 비밀번호 |

임시 비밀번호는 다시 시작할 때마다 바뀝니다. 비밀번호를 표준 오류에 출력할 수 없으면 시작에 실패합니다. 기본 인증은 로컬 연결이나 HTTPS에서 사용하세요.

리버스 프록시에서 TLS를 종료하면 `OWLMAIL_WEB_EXTERNAL_SCHEME`을 `https`로 설정합니다. 외부에 공개할 오리진은 `-web-external-url`로, 하위 경로는 `-base-pathname`으로 지정합니다.

## HTTP MCP 선택 도구

단독 실행 HTTP MCP에서 웹 사용자 이름과 비밀번호를 명시하고 웹과 MCP 양쪽 모두에서 Origin 검사를 유지하세요. stdio는 항상 읽기 전용 도구 7개만 제공합니다.

| 인수 | 환경 변수 | 기본값 | 설명 |
|---|---|---|---|
| `-mcp-extra-tools` | `OWLMAIL_MCP_EXTRA_TOOLS` | - | 0.17.1에서는 인증된 HTTP MCP에서 개별적으로 활성화할 도구 이름을 쉼표로 구분합니다. `get_attachment`와 `check_email`은 읽기 전용입니다. `mark_email_read`와 `delete_email`은 메일함을 변경합니다. |
| `-mcp-clients-file` | `OWLMAIL_MCP_CLIENTS_FILE` | - | `mcp-clients-file`로 HTTP 에이전트마다 별도의 Bearer 토큰과 도구를 지정하세요. `/mcp`만 Basic 인증에서 Bearer 인증으로 바뀝니다. 메일함은 계속 공유됩니다. |

`delete_email`은 기본적으로 삭제할 내용을 미리 보여 줍니다. 사용자에게 대상 ID를 표시하고 명시적으로 승인받은 후에만 같은 ID와 `dry_run: false`를 보냅니다. [MCP 세부 설정](../en/MCP-Reference.md#optional-http-tools)

## 다중 사용자용 예약 설정

일반 바이너리는 `doctor`의 설정 검사를 통과해도 `-mode multiuser` 모드로 시작하는 요청을 거부합니다. 다음 항목은 [격리된 검증용 빌드](../en/Multiuser-Candidate.md)에 적용됩니다. 이 모드에서는 MCP, 호환 REST API, S3, Relay, Webhook을 사용할 수 없습니다.

검증용 빌드에서 `0`을 지정하면 전체 메일함에 걸쳐 `-mail-max-messages`는 100000개, `-mail-max-disk-mb`는 10240 MiB로 제한됩니다. 한도를 넘는 새 메일은 거부하고 기존 메일은 보존합니다.

| 인수 | 환경 변수 | 기본값 | 설명 |
|---|---|---|---|
| `-multiuser-max-pending` | `OWLMAIL_MULTIUSER_MAX_PENDING` | 1000 | 소유자가 지정되지 않은 메일함 수의 상한 |
| `-multiuser-rcpt-per-minute` | `OWLMAIL_MULTIUSER_RCPT_PER_MINUTE` | 60 | SMTP RCPT를 통한 분당 새 메일함 생성 한도 |
| `-multiuser-auth-per-minute` | `OWLMAIL_MULTIUSER_AUTH_PER_MINUTE` | 120 | 분당 SMTP AUTH 시도 횟수 한도 |
| `-multiuser-max-messages` | `OWLMAIL_MULTIUSER_MAX_MESSAGES` | 10000 | 메일함별 최대 보관 메일 수 |
| `-multiuser-max-disk-mb` | `OWLMAIL_MULTIUSER_MAX_DISK_MB` | 1024 | 메일함별 최대 사용 용량(MiB) |
| `-pending-retention-days` | `OWLMAIL_PENDING_RETENTION_DAYS` | 7 | 소유자가 지정되지 않은 메일함의 메일 보관 일수 |
| `-pending-empty-retention-hours` | `OWLMAIL_PENDING_EMPTY_RETENTION_HOURS` | 24 | 소유자가 지정되지 않은 빈 메일함의 보관 시간 |
| `-pending-cleanup-interval` | `OWLMAIL_PENDING_CLEANUP_INTERVAL` | 1h | 소유자가 지정되지 않은 메일함의 정리 주기 |
| `-mode` | `OWLMAIL_MODE` | standalone | 일반 빌드는 `standalone`만 지원하며 `multiuser` 모드로 시작할 수 없습니다 |
| `-identity-namespace` | `OWLMAIL_IDENTITY_NAMESPACE` | main | 인증 제공자를 구분하는 네임스페이스 |
| `-identity-trusted-proxies` | `OWLMAIL_IDENTITY_TRUSTED_PROXIES` | - | 인증 헤더를 전달할 수 있는 신뢰할 프록시 범위 |
| `-identity-subject-header` | `OWLMAIL_IDENTITY_SUBJECT_HEADER` | X-Auth-User | 사용자의 고유 ID를 전달하는 헤더 이름 |
| `-identity-email-header` | `OWLMAIL_IDENTITY_EMAIL_HEADER` | X-Auth-Email | 이메일 주소를 전달하는 헤더 이름 |
| `-identity-verified-header` | `OWLMAIL_IDENTITY_VERIFIED_HEADER` | X-Auth-Email-Verified | 이메일 주소 인증 여부를 전달하는 헤더 이름 |
| `-claim-policy` | `OWLMAIL_CLAIM_POLICY` | - | 주소 귀속 정책. `verified-email` 또는 `explicit-history` |
| `-control-database` | `OWLMAIL_CONTROL_DATABASE` | - | 제어 데이터베이스의 절대 경로 |
| `-system-smtp-accounts-file` | `OWLMAIL_SYSTEM_SMTP_ACCOUNTS_FILE` | - | 시스템 SMTP 계정 파일 경로 |
| `-recipient-allowed-domains` | `OWLMAIL_RECIPIENT_ALLOWED_DOMAINS` | - | 메일을 수신할 수 있는 도메인 |
