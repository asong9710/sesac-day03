# 과목별 점수의 합계와 평균을 계산합니다.
scores = {"국어": 90, "수학": 85, "영어": 78}

total = 0
for subject in scores:
    total = total + scores[subject]

print("합계:", total)
print("평균:", total / len(scores))
