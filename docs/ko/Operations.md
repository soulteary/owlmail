# OwlMail 설정 예제

[설정 참조](Configuration-Reference.md) · [전체 운영 가이드(영어)](../en/Operations.md)

각 예제는 따로 실행하세요. OwlMail 바이너리를 준비한 뒤 1025번과 1080번 포트가 비어 있는지 확인하세요. 인증서와 개인 키 경로는 테스트 환경에 맞게 바꾸세요.

## 로컬 실행과 메일 보관

컨테이너 안에서는 SMTP와 웹 서비스가 모든 인터페이스에서 연결을 받습니다. 인증이 없는 메일함을 외부에 노출하지 않도록 [빠른 시작](../../README.ko.md)처럼 호스트에서 `-p 127.0.0.1:1025:1025`와 `-p 127.0.0.1:1080:1080`을 지정하세요.

새 테스트 디렉터리에서 다음 내용을 `owlmail.yaml`로 저장하세요. 시작할 때도 7일이 지난 메일을 삭제하므로 빈 메일함을 사용하세요. 메일함마다 하나의 프로세스만 쓸 수 있도록 설정하세요.

```yaml
smtp: 1025
web: 1080
mail-directory: ./mail
mail-retention-days: 7
```

```bash
./owlmail doctor -config ./owlmail.yaml
./owlmail -config ./owlmail.yaml
```

## 웹 HTTPS

```bash
./owlmail \
  -https \
  -https-cert /path/to/cert.pem \
  -https-key /path/to/key.pem \
  -web 1080
```

## 인바운드 SMTP 인증 모드

`-smtp-user`와 `-smtp-password`를 모두 생략하면 기본 **NO AUTH** 모드가
사용됩니다. 인증 없는 전송과 함께 SMTP 자격 증명을 요구하는 애플리케이션을 위해
임의의 PLAIN/LOGIN 자격 증명도 허용합니다. 두 값을 모두 설정하면 SMTP AUTH가
필수가 됩니다. 하나만 설정하면 NO AUTH로 조용히 돌아가지 않고 시작에 실패합니다.

자격 증명이 평문 연결을 통과하지 않도록 하려면 SMTP TLS와 함께
`-smtp-auth-require-tls`(또는 `OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true`)를
활성화하세요. 평문 SMTP는 PLAIN/LOGIN을 광고하거나 허용하지 않지만 STARTTLS 후와
SMTPS에서는 AUTH가 정상 작동합니다. NO AUTH 모드의 익명 전송은 그대로 유지됩니다.
활성화되고 사용 가능한 SMTP TLS 설정이 없으면 이 옵션을 켠 상태로 시작할 수
없습니다.

> [!WARNING]
> NO AUTH는 의도적으로 접근 제어를 제공하지 않습니다. 개발 호환성을 위해
> PLAIN/LOGIN을 TLS 없이도 사용할 수 있으므로 실제 자격 증명을 사용하기 전에
> TLS를 활성화하고 SMTP 리스너를 격리하세요.

### STARTTLS와 SMTPS

```bash
./owlmail \
  -tls \
  -tls-cert /path/to/cert.pem \
  -tls-key /path/to/key.pem \
  -smtps-port 0 \
  -smtp 1025
```

이 예시는 1025번 포트에서 STARTTLS를 사용하며 `-smtps-port 0`으로 추가 SMTPS 리스너를 비활성화합니다. 암시적 TLS의 기본 포트는 465입니다. 권한이 부족하면 더 높은 포트 번호를 선택하세요. 지정한 포트를 열 수 없으면 시작에 실패합니다.

## 테스트 SMTP 서버로 전달

두 예시 모두 `smtp.example.test`를 STARTTLS를 지원하는 테스트 서버로 바꾸세요. 인증이 필요하면 환경 변수 `OWLMAIL_OUTGOING_USER`와 `OWLMAIL_OUTGOING_PASSWORD`를 설정하세요.

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls
```

`starttls`는 서버가 STARTTLS를 알리지 않거나 TLS/인증서 검증에 실패하면
평문으로 다운그레이드하지 않고 실패합니다. `smtps`는 연결 시작부터 TLS를
사용하며 `plain` 모드에서는 AUTH를 허용하지 않습니다.

### 자동 전달

다음 내용을 `relay-rules.json`에 저장하세요. `qa@example.test`는 직접 관리하는 테스트 주소로 바꾸세요. `-auto-relay-addr`로 전달 주소를 지정하면 수신자 필터를 적용하지 않고 해당 주소로 전달합니다. 이 예제에서는 고정 전달 주소를 설정하지 마세요.

```json
[
  { "allow": "qa@example.test" }
]
```

```bash
./owlmail \
  -outgoing-host smtp.example.test \
  -outgoing-port 587 \
  -outgoing-tls-mode starttls \
  -auto-relay \
  -auto-relay-rules relay-rules.json
```
