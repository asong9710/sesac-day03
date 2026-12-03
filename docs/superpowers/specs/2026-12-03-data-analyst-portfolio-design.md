# Data Analyst Portfolio Design

## Intent

Create a concise Korean portfolio site that helps a busy recruiter understand Song Areum's data-analysis profile, see one concrete example of problem-solving, and contact her. The site will be hosted on Vercel and its GitHub repository will contain only the portfolio app.

## Goals

- Make the identity and value proposition easy to scan: “막힌 문제를 실행 가능한 해법으로 연결합니다.”
- Explain one case from problem through analysis and recommendation to measured outcome.
- Keep the page focused on this one case and route hiring inquiries through the existing application channel.
- Use the user's selected results-first report direction, with a clear type hierarchy and responsive desktop/mobile layouts.
- Use a mostly neutral grayscale palette. Reserve vivid cobalt blue for small emphasis areas such as the contact CTA and the +16% result; blue should occupy no more than 20% of the screen.
- Show employer names as industry labels, such as “소셜 카지노 게임사.”
- Keep the repository and deployment limited to the portfolio app, separate from the existing `sesac-day03` practice repository.

## Case Content

Use the return-user campaign case only:

- **Problem:** The team lacked a data-backed criterion for the campaign duration and reward level.
- **Analysis:** Compare ARPU/ARPPU cohorts by days after return and simulate expected revenue by retention period.
- **Recommendation:** Propose a minimum five-day retention-induction criterion.
- **Outcome:** Forecast about 13% incremental revenue; the actual A/B test showed about 16% higher revenue than the control group.

The headline support copy should state the case concretely, for example: “복귀 캠페인에서 최소 5일 잔존 유도 기준을 제안했고, A/B 테스트에서 대조군 대비 매출 16% 개선을 확인했습니다.” Detailed sections can expand the problem, analysis, recommendation, and result without adding other projects.

## Information Flow

1. Small portfolio wordmark and compact navigation.
2. Role and experience (“데이터 분석가 · 경력 4년 7개월”), followed by the name “송아름” once in large type.
3. The value proposition, then the single case-based proof sentence.
4. A results-first highlight for the A/B outcome.
5. One detailed case section with problem, analysis, recommendation, and outcome.
6. A contact section with a clearly fictional `contact@example.com` placeholder and email buttons ready for a later address update.

Do not include a profile-photo placeholder or image, multiple project cards, case filters, AI claims, employer names, the real email address, home address, date of birth, or phone number. Use only the reserved example address `contact@example.com` until the user supplies a real contact address. Do not expose the original resume PDF in the first release; its personal details have not been sanitized for public download.

## Approaches

1. **Static HTML/CSS one-pager — selected.** Fits one page and one case, needs no dependency or server logic, and deploys directly from the GitHub repository to Vercel.
2. **React/Vite one-pager.** Supports richer interactive behavior, but there is no interaction requirement that justifies its extra build setup.
3. **Next.js portfolio.** Supports multiple routes and server features, but the current scope has one page and no backend.

The user selected the static-page approach. Keep the source under a dedicated `sesac_my_portfolio` directory and push only that app's files to a private GitHub repository with the same name. Connect the repository to Vercel and publish a production deployment.

## Constraints and Builder Decisions

- The current `sesac-day03` workspace contains unrelated practice files and uncommitted changes; do not stage or push them.
- Use semantic HTML and responsive CSS, without adding a framework or dependency unless a concrete need appears.
- The site is Korean-first. Use the exact approved headline and one flagship case.
- Use the reserved placeholder address `contact@example.com` in email buttons; omit the resume's real email, phone number, home address, and birth date.
- Keep the Vercel project linked to the new GitHub repository so later pushes can trigger deployments.

## Not in Scope

- Resume PDF generation or public download.
- Additional case studies, JD-specific switching, AI content, analytics, CMS, backend, or custom domain.
- Publishing the existing practice repository or any files outside the portfolio app.
