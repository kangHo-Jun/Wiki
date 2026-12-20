# 8baae0e 독립 검토와 대산 소재 10선 편집 판정

[검토 대상](../../outputs/daesan-nextgen-engine/high-edge-candidates-2026-12-19.md)에서 독자의 판단을 바꾸는 새 정보, 대산의 기존 답변과 차이, 근거가 허용하는 범위를 검토했다. 우선 기획 3개, 각도 수정 6개, 기존 글 보강 1개다. 1·2번을 합치면 신규 기획은 최대 8편이다. 발행 승인이나 시장 전체의 독창성 판정은 아니다.

## 비교 범위

- [발행 사이트맵](https://blog.daesan.ai/sitemap.xml)의 URL 86개 중 홈·카테고리·소개·문의 9개를 제외한 글 77개를 동일 경로의 로컬 배포 HTML 본문과 매칭했다. 방부목 가격·데크 비교·오크 이음·집성목 가격·이보드 가격 5편은 현재 공개 HTML의 본문과 공백 정리 후 일치했다.
- posts.sqlite를 읽기 전용으로 열어 published 87행(Blogger 78, 네이버 9)을 검색했다. 초안·예약·취소·삭제는 발행 근거에서 제외했다. 이전 도메인 이관본과 중복되므로 합산하지 않았다.
- [대산 네이버 RSS](https://rss.blog.naver.com/daesan3833.xml) 50개 ID의 본문을 확인했다. 기존 수집본 29개와 추가 공개 본문 21개다. 과거 네이버 TXT 394개도 별도 대조했다. 전 채널의 고유 발행 건수와 전수 무중복은 주장하지 않는다. 과거 글은 날짜와 파일 SHA256 앞 10자리로 식별한다.
- 한글 정규화 및 공백·기호 제거 후 자재명, 증상, 공정과 판단 조건을 조합해 본문을 검색하고 인접 문단을 읽었다. 주요 검색어는 폼본드·우레탄폼·경화·절단, 방부목·지면·절단면·도금·약제·도장, 접착선·이음선·단차, 나사산·반나사·접시머리, 오일·도막·환기, PVC몰딩·열팽창·색상이다. 검색어가 없는 우회 표현은 놓쳤을 수 있다.
- 기획 메모 103건과 발행본은 서로 다른 비교군이다. 10개가 모두 보류 36개에서 나왔다는 설명도 해당 커밋의 실행과 다르다. 1·2·6번 원자료 ID는 검토 대기, 나머지 7개는 보류였다. 엔진의 원자료 해석과 편집된 10선 문장 자체는 다르다.

## 10건별 가장 강한 반론과 살릴 부분

|번호·판정|기존 독자가 이미 아는 내용|새 판단과 반론|편집 결정|
|---|---|---|---|
|1 A-E04 수정|[이보드 가격](https://blog.daesan.ai/eboard-price-size)과 [네이버 이보드](https://blog.naver.com/daesan3833/224520487691)는 접착·틈 충전의 용도를 다룬다. 2023-07-05 b2cd174e9a도 접착 후 틈 충전과 커터 정리를 설명했다.|[충전폼 기술자료](https://www.soudal.hr/sites/default/files/soudal_api/document/F0040972_0001.pdf)의 절단 가능 시간은 하중 지지 시험값으로 쓸 수 없다. 기존 글에 쓰인 제품과 동일하다는 근거도 없다.|2번과 한 편으로 묶어 발주할 때 통에 표시된 용도와 확인해야 할 항목을 비교한다.|
|2 A-E03 수정|1번과 같은 독자 질문이다. 서로 다른 제품의 숫자만 바꿔 두 편을 쓰면 반복된다.|[접착폼 기술자료](https://www.soudal.com/sites/default/files/soudal_api/document/F0032926_0001.pdf) 1쪽의 약 8분은 표면막 형성, 약 50분은 절단, 약 12시간은 최종강도다. 30mm 비드·20°C·상대습도 65% 조건이다. 체크리스트의 ‘작업시간 8분’은 오기다.|표면막·절단·후속작업·최종강도를 분리한다. 지지대 제거 시점은 이 표에서 도출하지 않는다. ‘하자가 난다’는 인과 단정 삭제.|
|3 O-E01 보강|[방부목 규격 및 가격](https://blog.daesan.ai/treated-lumber-size-price) 본문과 FAQ가 색상 판별 한계, 사용환경 등급과 품질표시를 이미 안내한다. [데크 비교](https://blog.daesan.ai/treated-vs-natural-wood-decking)도 지면 접촉과 배수를 다룬다.|[AWPA](https://awpa.com/info/technical/homeowners) 끝단 라벨 항목은 새롭지만 독자가 내리는 주문 결정은 같다.|현행 글에 실제 유통 라벨 판독 예시 추가. 미국 UC와 국내 등급의 직접 치환 금지.|
|4 O-E03 우선 1|위 두 글은 절단면 후처리와 스테인의 한계를 다룬다. 2022-03-15 6842c09317은 절단면 스테인 도포를 강조했다.|새로운 결정은 재단 전에 어느 끝을 남길지다. [영국 TDCA 안내](https://www.tdca.org.uk/faqs/timber-decking-questions/why-do-i-need-to-re-treat-cut-ends-of-treated-timber/)는 적용 대상 기둥의 미절단 끝을 지중으로 안내한다. 지중 사용이 허용된 자재인지 먼저 확인해야 한다.|‘방부목 기둥을 줄일 때 어느 끝을 자를까?’ 공장 끝·현장 절단 끝을 나란히 그린다. 국내 취급품 처리 지침 확인 전 일괄 처방 금지.|
|5 O-E04 수정|데크 비교 글은 이미 철물 적합성을 묻는다. [타카핀 글](https://blog.daesan.ai/tacker-pin-types-size-price)도 녹 방지와 재질을 구분한다.|[Simpson 안내](https://www.strongtie.com/solutions/corrosion/wood-connectors-fasteners)의 차별점은 처리 약제·보유량과 습윤 환경을 체결재 사양에 연결하는 순서다. 얼룩만으로 부식 원인이나 구조 상태를 단정할 수 없다.|‘데크 피스를 고르는데 왜 목재 라벨까지 필요할까?’ 실제 제품 조합 자료가 없으면 코팅 추천은 보류.|
|6 O-E02 수정|데크 비교 글은 재도장 주기를 조건별로 구분한다. 과거 2022-11-24 a4cfa785fe도 유지관리 주기를 설명했다.|처음 칠하는 날과 다시 칠하는 주기가 다르다. [YellaWood 안내](https://www.yellawood.com/resources/product-education/sealing-pressure-treated-wood/)는 발수처리와 재건조 제품별 차이를 다룬다. 국내 ‘3~6개월 통념’이 흔하다는 증거는 없다.|‘같은 날 들어온 방부목 두 묶음, 첫 칠 날짜도 같을까?’ 제품 상태와 도료 설명서를 대조한다.|
|7 T-E04 우선 2|[오크 상판 이음](https://blog.daesan.ai/oak-panel-finger-joint-solid-stave)과 [집성목 종류](https://blog.daesan.ai/laminated-wood-types-price)는 이음 배치와 외관 선택을 설명한다.|새로운 질문은 클레임 접수 때 선이 낮아 보이는지 틈이 실제 열린 것인지다. [USDA 10장](https://research.fs.usda.gov/download/treesearch/62250.pdf)은 수분 분산 전 가공으로 접합부가 내려앉을 가능성을 설명한다. ‘접착 파괴가 아니다’도 근거를 넘어선다.|‘집성판 이음선이 움푹해 보일 때, 어떤 사진을 더 찍을까?’ 사광 사진·옆면·가공 순서를 요청한다. 사진만으로 정상·불량 확정 금지.|
|8 H-E01 우선 3|2023-05-03 d6123b9bc3은 머리와 날 종류를, [ABS 도어 재단](https://blog.daesan.ai/abs-door-trimming-core)은 나사산이 물릴 심재를 설명한다.|[fischer 제품 사양](https://www.fischer-international.com/en/products/screws/chipboard-screw-powerfast-ii/chipboard-screws-with-countersunk-head-tx-drive/powerfast-fpf-ii-ct25p-bc)에 총길이 80mm와 나사산 길이 45mm가 따로 적힌 예가 있다. 부분나사산의 밀착 기능과 머리의 마감 기능을 구분한다.|‘80mm 목재나사에 왜 45mm가 한 번 더 적힐까?’ 포장과 두 부재 단면을 함께 보여준다. 강도·허용하중 추정 금지.|
|9 C-E03 수정|2022-07-05 660ddc2d96은 오일 마감 외관을, [멀바우 글](https://blog.daesan.ai/merbau-laminated-wood-price-size)은 표면 마감을 다룬다.|[Osmo 제품자료](https://osmouk.com/downloads/polyx-oil-original-product-information.pdf)는 과도포와 환기 부족에 따른 건조 지연을 뒷받침한다. 두께별 장기 내구성 실험은 아니다.|‘같은 오일을 발랐는데 한쪽만 늦게 마르는 이유’로 좁힌다. 기존 도막의 종류와 적합성을 먼저 확인한다.|
|10 F-E02 수정|2022-01-10 c62e5ed6fa는 실내 PVC 몰딩 재질을 소개한다. [마이너스 몰딩 글](https://blog.daesan.ai/minus-molding-same-name-different-size)은 치수 차이를 다룬다.|[AZEK 2024 지침](https://azekexteriors.com/docs/default-source/warranty/azek-trim-moulding-install-guide-2024.pdf)의 긴 외장 트림·열·어두운 색 조합은 신선하다. 국내 실내 몰딩과 제품·환경이 다르다.|해외 외장재 사례로 한정한다. 대산 취급품의 동일 조건 자료가 없다면 국내 시공 팁으로 발행 보류.|

## 엔진 재검증

- 8baae0e 로컬과 격리 추출본 E2E 각 17/17, 하네스 전 단계 통과. 기존 6개 허위 주장은 보류, 문자열 false 거부. 이전 합성 변형 5건은 모두 검토 대기, 자동 등록 0건. 실제 9개 자재군 45건은 대기 9·보류 36·자동 등록 0건. 정상 해시 재승인의 v2 연결 테스트 통과.
- [반복 승인 회귀](recheck-8baae0e.py)를 프로젝트 루트에서 python3 -B docs/audits/recheck-8baae0e.py 로 실행하면 실패를 재현한다. 미승인 A를 검토한 후 같은 ID의 B에 과거 ID 단독 승인을 전달하면 한 번은 차단되지만 같은 요청을 재시도하면 B가 활성화된다. 첫 차단 때 STM의 비교 해시가 이미 B로 바뀌며, 기존 활성 LTM이 없는 조건에서 다음 요청의 변경 감지가 사라진다. 승인 없는 기본 실행에서 자동 등록됐다는 의미는 아니다.
- 검토 시 발급한 내용 해시를 모든 승인 및 DB 저장 경로에서 필수로 요구하고 재시도에도 동일하게 검사한다. 수정 전에는 사람 검토용 목록만 사용한다. 검증은 임시 DB와 로컬 자료로 수행했고 운영 위키를 사용하지 않았다.
