# 요구사항
- https://www.aitimes.com/news/articleList.html?view_type=sm
- 위 URL의 전체기사 항목의 기사를 수집

## 만들 파일과 실행
- 수집된 데이터 저장은 collect/news_aitimes.csv
- 수집하는 로직은 collect/aitimes.py
- 실행: 사용자가 직접 실행할 것이므로, 테스트만 진행하고 로직을 실행하는 코드만 결과물로 출력
- 기술 사항: 아래 코드를 참고하여 데이터 수집
```
async (page) => {
  const articles = [];

  for (let n = 1; n <= 10; n++) {
    const url = new URL(
      "https://www.aitimes.com/news/articleList.html"
    );
    url.searchParams.set("page", String(n));
    url.searchParams.set("view_type", "sm");

    await page.goto(url.toString(), { waitUntil: "domcontentloaded" });

    const titleLinks = page.locator(
      "li.altlist-webzine-item h2.altlist-subject a[href*='articleView.html']"
    );
    await titleLinks.first().waitFor({ state: "attached" });

    const rows = await titleLinks.evaluateAll((links) =>
      links.map((link) => {
        const item = link.closest("li");
        const info = [...item.querySelectorAll(".altlist-info-item")]
          .map((el) => el.innerText.trim());

        return {
          title: link.innerText.trim(),
          url: link.href,
          summary: item.querySelector(".altlist-summary")?.innerText.trim() ?? "",
          category: info[0] ?? "",
          author: info[1] ?? "",
          date: info[2] ?? "",
        };
      })
    );

    articles.push(...rows.map((row) => ({ page: n, ...row })));
  }

  return articles;
}
```

## 요구사항 체크리스트(필수)
- [v] 1. 네트워크 등의 이슈로 끊긴 경우 이전에 저장된 자료는 건너뛰고 새로운 정보만 수집할 수 있도록 안정적인 로직 구현해야 함.
- [v] 2. 같은 링크가 중복해서 나오지 않아야 함
- [v] 3. 수집할 기사 정보는 제목, 날짜(2026-12-02 17:50 꼴), 기자, 링크 여야 함.
- [v] 4. 엑셀로 열어도 한글이 깨지지 않아야 함.
- [v] 5. CSV에는 어디에도 올리지 않아야 함.
- [v] 6. 요청 사이에 1초씩 쉼을 넣어야 함.
- [v] 7. 파이썬 기본 모듈만 사용하여 수집해야 함.
- [v] 8. 진행상황 확인(2/10 수집 중...)이 가능해야 함.