from common import *
cases={'223267436139':[19,30,31,33],'222620705499':[14,20,21,22,25,27,28],'222438057434':[17,20,21,24,25,26,27,28,29,30,31,32,33,34,35],'223326358988':[15,16,17,22,25,28,29,30,31,34,35,36]}
# Abstract public decision descriptions. No original client data.
catalog=['규격별 가격 변화 따로 계산','데크 연속 길이별 배치 비교','마감 변경 때 시험 대상 재확인','재단면 마감비 비교','공사 중 노출과 영구 노출 구분','대체품 규격과 이음 재배치','천장 부속별 출고 대조','원판 재단 수율','묶음 유효면적','착색과 상도 순서','합판 규격별 단가 역전','오크 변색 위치와 고정점 대조','포장 전 오일 전이 재검사','자작합판 양면 등급별 합격률','벽재 교체 시 줄눈과 하지 단면 대조','원목 산지와 가공국 구분','천장 부분교체 면취 일치','소음 발생방과 청취방 구분','멀바우 반점 마감 전후 대조']
prompts=[]
for k,ns in cases.items():
 src={n:lines(k)[n] for n in ns}
 text=json.dumps(src,ensure_ascii=False)
 assert not re.search(r'\w@\w|https?://|\d{2,4}-\d{3,4}-\d{4}',text)
 prompts.append('과거 대산 공개 글의 아래 발췌만 읽고 인테리어 업자의 실제 결정을 바꿀 비수치 가설 하나를 발굴하라. 원문 요약, 단가 계산, 인과 단정 금지. 반례를 찾을 비교 시험을 설계하라. 기존 지식 중 판단과 행동이 대응하는 하나만 고르고 제품명만 같거나 관련 없으면 0. 한국어 JSON 객체만 출력. row=주 근거 행 정수, question=질문, hypothesis=조건부 예측, falsifier=기각 조건, action=행동, key=기존 지식 번호 정수, reason=연결 근거 또는 거절 사유. 각 문장은 간결하게.\n기존 지식 '+json.dumps(dict(enumerate(catalog,1)),ensure_ascii=False)+'\n발췌 '+text)
save('prompts',prompts)
save('cases',cases)
