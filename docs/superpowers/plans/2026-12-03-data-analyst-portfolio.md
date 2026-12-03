# Data Analyst Portfolio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and publish a concise Korean one-page portfolio for Song Areum at Vercel from a dedicated `sesac_my_portfolio` GitHub repository.

**Architecture:** Implement a static HTML/CSS page with no build step or JavaScript dependency. Keep the app in its own folder and initialize/push only that folder as the requested repository, then link that remote repository to a Vercel project.

**Tech Stack:** Semantic HTML5, responsive CSS, Git, GitHub CLI, Vercel Git integration.

**Spec:** `docs/superpowers/specs/2026-12-03-data-analyst-portfolio-design.md`

## Global Constraints

- Use the exact headline: “막힌 문제를 실행 가능한 해법으로 연결합니다.”
- Include only the return-user campaign case and employer label “소셜 카지노 게임사.”
- Keep the palette mostly grayscale; vivid cobalt accents occupy no more than 20% of the screen.
- Include role and experience “데이터 분석가 · 경력 4년 7개월” and show “송아름” once in large type.
- Use only the reserved placeholder `contact@example.com` for email buttons; omit the resume's real email, phone, home address, and birth date.
- Omit photo placeholders, other case studies, AI claims, and resume PDF.
- Keep all unrelated `sesac-day03` files and changes out of the new GitHub repository.

## Review Focus

- Narrow viewports: headings and metrics wrap without clipping or unintended single-word lines.
- Long Korean copy: readable line lengths and clear spacing in the single case narrative.
- Accessibility: semantic landmarks, heading order, visible focus, and sufficient text contrast.
- Contact link: opens a composed email to the approved address.
- Repository boundary: only portfolio app files are committed and pushed.

---

### Task 1: Build the static portfolio page

**Files:**
- Create: `sesac_my_portfolio/index.html`
- Create: `sesac_my_portfolio/styles.css`
- Create: `sesac_my_portfolio/README.md`
- Create: `sesac_my_portfolio/.gitignore`

**Interfaces:**
- `index.html` links `styles.css` and contains all page content and navigation anchors.
- `styles.css` provides responsive layout, grayscale tokens, and small cobalt accents.
- `README.md` documents local preview, the placeholder email update point, and the public content/privacy boundary.

- [x] **Step 1: Write the HTML document structure and exact Korean copy**

  Implement the role/name/value proposition, results-first +16% highlight, one return-campaign case (problem → analysis → recommendation → result), and email contact section. Use semantic landmarks and anchor IDs for navigation.

- [x] **Step 2: Style desktop and mobile layouts**

  Set a calm grayscale base with cobalt reserved for the contact action and result marker. Use responsive type sizing, bounded text measure, generous spacing, and wrapping that keeps the headline legible at narrow widths.

- [x] **Step 3: Add minimal app documentation and ignore rules**

  Document that the app is dependency-free and explain how to preview `index.html`; ignore operating-system/editor artifacts.

- [x] **Step 4: Inspect implementation against the approved spec**

  Reviewed source and responsive CSS for copy accuracy, privacy omissions, semantic structure, and layout rules. The revised report layout makes the +16% result the hero focal point, removes repeated English micro-labels, and routes hiring inquiries through the existing application channel without publishing direct contact details. Used Playwright visual inspection at 1440px, 390px, and 320px widths; no horizontal overflow or browser console errors. No automated tests were added or run.

### Task 2: Publish the app repository

**Files:**
- Git repository root: `sesac_my_portfolio/`

**Interfaces:**
- Remote: private GitHub repository `asong9710/sesac_my_portfolio`.
- Production branch: `main`.

- [x] **Step 1: Initialize Git inside the app folder and inspect the exact file list**

  Confirm the staged candidate contains only app files. Do not stage or commit from the parent `sesac-day03` repository.

- [x] **Step 2: Create the private GitHub repository and push `main`**

  Use the authenticated GitHub CLI session, when available, to create the named private remote and push only the app repository.

### Task 3: Connect Vercel and publish production

**Files:**
- Vercel project: `sesac-my-portfolio` or provider-normalized equivalent.

- [x] **Step 1: Link the GitHub repository to the user's Vercel team**

  Use the Vercel Git integration and static HTML defaults; no framework build command is needed.

- [x] **Step 2: Confirm production deployment status and URL**

  Read the deployment record and provide its production URL and status. If authentication blocks GitHub creation/linking, stop at the exact missing sign-in action and preserve the finished app locally.

> Deployment is `READY` and publicly accessible after disabling SSO protection for this portfolio project only with the user's explicit approval.
