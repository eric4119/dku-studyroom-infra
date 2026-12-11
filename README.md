# 단국대학교 스터디룸 예약 서비스

단국대학교 학생이 15개 스터디룸의 시간표를 확인하고 예약하거나 취소할 수 있는 실습용 웹 서비스다. 예약은 09:00~22:00, 30분 단위이며 한 학생이 하루에 한 건, 최대 3시간 이용할 수 있다. 체험 계정 세 개로 검증했다.

## 구성

요청은 로드 밸런서 VM의 HAProxy에서 앱 VM 두 대로 분산된다. 각 앱 VM에서는 Nginx가 화면을 제공하고, `/api/` 요청을 같은 VM의 Gunicorn/Flask에 전달한다. 두 앱은 공용 MariaDB에 예약을 저장한다. HAProxy는 각 앱의 `/api/health`에서 HTTP 200이 반환되는지 확인한다.

| 경로 | 내용 |
|---|---|
| `terraform/` | Solid Cloud VM 네 대, 입력 변수, 사설 IP 출력 |
| `app/` | 예약 화면과 Flask API |
| `config/` | HAProxy, Nginx, systemd 설정 |
| `database/schema.sql` | 예약 테이블, 중복 방지 제약, 조회 인덱스 |
| `evidence/` | Terraform 검사, 시나리오 시험, 백업·복원 결과 |
| `tests/` | 부하 시험, 정책 검사, S1 비교, DB 복구 스크립트 |

## 인프라 배포

1. Solid Cloud 콘솔에서 CloudStack API Key, Secret Key, Shared Network UUID를 확인한다. 학교 VPN을 연결한다. VM 접속용 공개키는 Terraform 코드가 읽는 로컬 경로인 `~/.ssh/dku-studyroom.pub`에 둔다. 개인키는 로컬에만 둔다.
2. `terraform/`에서 `terraform.tfvars.example`을 참고해 로컬 입력값을 준비한다. 실제 값은 `TF_VAR_api_key`, `TF_VAR_secret_key`, `TF_VAR_shared_network_id` 환경 변수나 제출 대상에서 제외한 로컬 `terraform.tfvars`로 전달한다.
3. 아래 명령에서 계획을 먼저 검토한다. 신규 환경에서는 VM 네 대가 생성 대상으로 표시돼야 한다. 배포 후 출력된 사설 IP 네 개를 기록한다.

```sh
terraform init
terraform fmt -check -recursive
terraform validate
tflint
terraform plan
terraform apply
terraform output instance_private_ips
```

배포 구성은 Small 3대와 Medium 1대로, 총 5 vCPU와 RAM 10 GiB를 사용한다. 각 VM의 루트 디스크는 20 GiB다. 기존에 종료만 했거나 복구 가능 상태로 삭제한 자원은 할당량을 계속 차지할 수 있으므로, 배포 전에 콘솔의 사용량을 확인한다.

## VM 설정 및 확인

Terraform은 VM과 SSH 공개키 설정을 구성한다. 아래 애플리케이션 설치와 배포는 VM에 SSH로 접속해 진행한다. 새 VM의 IP가 기존 설정과 다르면 방화벽, 서비스 환경 파일 및 HAProxy 설정을 새 IP에 맞춰 수정한다.

1. **DB VM**에 MariaDB를 설치하고 실행한다. 빈 `studyroom` 데이터베이스를 만든 후 `database/schema.sql`을 가져온다. 이 파일에는 기존 테이블을 지우는 구문이 있으므로 데이터가 있는 DB에는 실행하지 않는다. 앱 계정은 각 앱 VM의 IP에서만 접속할 수 있도록 만들고, `studyroom.*`에 `SELECT, INSERT, UPDATE, DELETE`만 부여한다. MariaDB는 DB VM의 사설 IP에서 수신하도록 설정하고, SSH를 허용한 후 TCP 3306의 접속 원본을 앱 VM 두 대로 제한한다.
2. **앱 VM 두 대**에 `nginx`, `gunicorn`, `python3-flask`, `python3-pymysql`을 설치한다. `app/app.py`와 `app/index.html`을 각각 `/home/ubuntu/studyroom-api/`에 복사하고, `index.html`은 Nginx 문서 경로인 `/var/www/html/index.html`에도 설치한다. `/etc/studyroom-api.env`를 권한 600으로 만들어 `STUDYROOM_DB_HOST`와 `STUDYROOM_DB_PASSWORD`를 설정한다. `config/studyroom-api.service`를 `/etc/systemd/system/`에 복사한 후 `sudo systemctl daemon-reload`, `sudo systemctl enable --now studyroom-api`를 실행한다.
3. **앱 VM 두 대**에 `config/nginx-studyroom.conf`를 `/etc/nginx/sites-available/studyroom`으로 복사하고, `/etc/nginx/sites-enabled/default` 링크가 해당 파일을 가리키도록 한다. `sudo nginx -t`로 검사한 뒤 Nginx를 실행하거나 다시 불러온다. 각 앱 VM에서 `curl -fsS http://127.0.0.1/api/health`로 DB 연결까지 확인한다.
4. **로드 밸런서 VM**에 HAProxy를 설치한다. `config/haproxy.cfg`를 `/etc/haproxy/haproxy.cfg`로 복사하고 `server app1`, `server app2` 줄에 새 앱 사설 IP를 넣는다. `sudo haproxy -c -f /etc/haproxy/haproxy.cfg`가 통과하면 HAProxy를 실행한다. VPN 환경에서 브라우저로 로드 밸런서 IP를 열고 예약 화면을 확인한다. `/api/health`의 `X-Backend` 헤더로 두 앱이 응답하는지도 확인할 수 있다.

## 백업과 복구

DB VM에서 `sudo mariadb-dump --single-transaction studyroom` 출력으로 예약과 시간 칸 테이블을 백업한다. 덤프는 비공개로 보관한다. 복원할 때는 별도 빈 DB에 먼저 가져오고 두 테이블의 행 수와 데이터를 비교한다. 실제 서비스로 복원해야 한다면 쓰기 요청을 중지하고 백업 시점을 확인한 뒤, 복원한 DB 대상으로 검증을 마치고 서비스를 전환한다.

첫 번째 시험에서는 예약 1건과 예약 시간 칸 6개를 별도 DB에 복원했고, 덤프를 가져오는 데 55ms가 걸렸다. 추가 시험에서는 같은 VM 내 임시 MariaDB 인스턴스를 새로 띄워 복구 절차를 측정했다. 격리 DB 중단부터 복원과 조회·쓰기 검증까지 2.26초, 시험 백업 시작부터 장애 주입까지 2.04초가 걸렸다. 백업 이후의 시험 예약 1건은 복원 과정에서 손실로 집계했다. 전체 서비스 복구는 VM 재구축, 백업 전송, 앱과 로드 밸런서 전환을 포함하는 별도 검증 범위다.

## 검증 결과

| 항목 | 관측 결과 |
|---|---|
| 예약 | 생성 201, 조회 200, 중복 예약 409, 취소 204 |
| 앱 이중화 | 한 앱에서 만든 예약을 다른 앱에서 조회하고 취소함 |
| S1 앱 장애 | 앱 1 중단 직후 HTTP 502 2건 관측. 이후 앱 2에서 HTTP 200 응답. 앱 1은 제외된 뒤 약 12.04초 후 분배에 복귀 |
| S2 피크 조회 | 50건/s를 목표로 30초간 요청 1,500건 전송. 인덱스 추가 전후 p95는 299.8ms와 111.9ms, 오류는 모두 0건 |
| 재현성 | 서비스 VM 4대에 대한 변경 없음 확인. 별도 시험 VM 1대는 생성·삭제·재생성·최종 정리 확인 |
| 정적 분석 | Terraform fmt·validate와 TFLint 통과 |
| 정책 검사 | 실제 Terraform 계획에서 VM 4대 이하와 VM당 루트 디스크 20 GiB 이하를 확인했다. 시험 입력에서 VM 5대와 21 GiB 디스크를 각각 차단했다. |
| S1 격리 비교 | 헬스체크 간격을 2초에서 1초로 줄이자 제외 중앙값은 3.25초에서 1.50초, 재편입 중앙값은 2.25초에서 1.50초, HTTP 502 합계는 19건에서 8건으로 줄었다. |
| 격리 DB 복구 | 복구 시간 2.26초, 복구 지점 차이 2.04초 |

부하 수치는 예약 조회에 한정되며, 전후 한 번씩 측정했다. 피크 응답시간 차이 전체를 인덱스 효과로 볼 수는 없다. 서비스는 체험 계정으로만 검증했고, HAProxy와 DB는 각각 한 대라 두 지점의 장애는 앱 이중화만으로 해결되지 않는다.

## 추가 실습 재현

학교 VPN에 연결하고 저장소 루트에서 실행한다. `LB_IP`와 `DB_IP`는 Terraform 출력에서 확인한 각 VM의 사설 주소로 설정한다.

```sh
(cd terraform && python3 ../tests/check_tf_plan.py)

terraform -chdir=terraform output instance_private_ips

ssh -i "$HOME/.ssh/dku-studyroom" -o IdentitiesOnly=yes "ubuntu@$LB_IP" 'python3 -u -' < tests/compare_s1_haproxy.py

ssh -i "$HOME/.ssh/dku-studyroom" -o IdentitiesOnly=yes "ubuntu@$DB_IP" 'python3 -u -' < tests/measure_db_recovery.py
```

첫 번째 검사는 Terraform 계획을 임시 파일로 처리한다. 필요한 입력 변수가 설정되어 있지 않으면 실행 중에 묻는다. 위반 시험은 계획에서 읽은 데이터를 메모리에서 바꿔 실행한다. S1 비교는 로드 밸런서 VM의 루프백에 띄운 별도 HAProxy 두 개로 진행한다. 복구 시험은 DB VM의 전용 Unix 소켓과 임시 데이터 디렉터리를 사용한다.

| 시험 | 실행 로그 |
|---|---|
| 정책 검사 | [12_policy_check.log](evidence/12_policy_check.log) |
| S1 헬스체크 비교 | [13_s1_healthcheck_comparison.log](evidence/13_s1_healthcheck_comparison.log) |
| 격리 DB 복구 | [14_db_recovery_objectives.log](evidence/14_db_recovery_objectives.log) |


## 제출 전 확인

Terraform 상태 파일, 실제 `terraform.tfvars`, DB 비밀번호 파일, 백업 덤프와 SSH 개인키는 제출하지 않는다. 증빙에 IP, 계정 정보, 키가 표시되면 가린 사본을 제출한다. `terraform/.terraform.lock.hcl`은 플러그인 버전을 맞추기 위해 포함한다.

## GitHub 저장소

[스터디룸 예약 서비스 저장소](https://github.com/eric4119/dku-studyroom-infra)
