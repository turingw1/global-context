<p align="center">
  <a href="https://claude.com/product/claude-code"><img src="https://github.com/user-attachments/assets/019a5f2d-808d-484c-8117-def98543f1ae" width="96" alt="Claude Code"></a>
  <a href="https://openai.com/codex/"><img src="https://github.com/user-attachments/assets/0c15a61a-bcbc-4daf-b7f8-07d2738c415b" width="96" alt="Codex"></a>
  <a href="https://www.deepseek.com/harness/"><img src="https://github.com/user-attachments/assets/8cc6bfd9-a236-4586-bf6f-c90cc3038f25" width="96" alt="DeepSeek Harness"></a>
  <a href="https://www.workbuddy.cn/"><img src="https://github.com/user-attachments/assets/e934b9a6-c2b1-4cc9-8a14-860f04084a92" width="96" alt="WorkBuddy"></a>
  <a href="https://antigravity.google/"><img src="https://github.com/user-attachments/assets/6c3d6ddb-b364-4d3c-86b7-ff796bd3527b" width="96" alt="Antigravity"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://github.com/user-attachments/assets/71a6a599-b4da-4677-8ded-9661856a79c1">
    <img src="https://github.com/user-attachments/assets/3d98fae7-465b-49d2-bb3d-28cc46d8ba26" width="520" alt="Global College, Global Context">
  </picture>
</p>

<p align="center"><strong>Context is everything you need for undergraduate tasks.</strong></p>

<p align="center"><a href="README.md">中文</a> | <b>English</b></p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#what-you-can-ask">What you can ask</a> ·
  <a href="#how-to-set-it-up">How to set it up</a> ·
  <a href="#recommended-context">Recommended context</a> ·
  <a href="#honor-code">Honor Code</a>
</p>

For undergraduate coursework, where the requirements are clear and the answers are well defined, model capability is no longer what limits the quality of your agent's output. What matters is whether your agent has all the context that you have.

Models can already write code, read papers and make slides. When the output is not good enough, it is usually because nobody told the agent what the instructor wants. Those requirements are scattered across lectures, slides, assignments, and that message someone just posted in the group chat.

So we connect the context of all four undergraduate years at SJTU Global College (GC) to your agent, including courses, academic affairs, degree requirements and overseas programs. You only need to set it up once. From course selection to graduation, all of it is kept in one folder on your own computer, and any agent you use can read it.

![Animated diagram: courses, academic notices, rules, overseas programs, grades, messages and advice from other students flow into a local workspace, where the agent collects, cross-checks, drafts and reviews, then sends the result back to you for approval](https://github.com/user-attachments/assets/8b05ccb8-9b59-4e91-9943-9f8f96f7a60f)

## Quick Start

**Let your agent set it up (recommended).** Send this message to Claude, Codex, or whichever agent you normally use. It will download the project and set it up for you.

```text
Download https://github.com/turingw1/global-context and follow its AGENTS.md to set it up.
```

**Or run one command yourself.** You need Git and Python 3.9 or later. On a Mac, run this in the terminal:

```bash
git clone https://github.com/turingw1/global-context && \
  python3 global-context/tools/setup.py --wait 600
```

On Windows, run this in PowerShell:

```powershell
git clone https://github.com/turingw1/global-context; py global-context/tools/setup.py --wait 600
```

Either way, a web page will open. Follow the instructions on it to create a Canvas token and paste it in. When the setup is done, open the `~/GC/manager` folder with your agent and start asking.

## What you can ask

- **"I missed class last Thursday. What did I miss?"** The agent goes through the full lecture recording and the slides, checks them against the messages in the group chat, and tells you what to catch up on and when it is due.
- **"Draft my midterm presentation using the instructor's template."** It first finds the template and the requirements mentioned in class, and only then starts working on the slides.
- **"How many credits do I still need?"** It checks the degree requirements for your class year, works out which courses are left, and helps you plan the remaining semesters.
- **"I want to go to UMich. Dual degree or GDP?"** It compares the entry requirements, timelines and application materials of the two programs based on the year you are in.
- **"Why did I get zero on JOJ?"** It reads the judge log together with the assignment requirements, finds out what went wrong and fixes it.
- **"What deadlines do I have left?"** It puts the deadlines of all your courses into one table, with the most urgent ones first.

The same context also works when you write a resume, look for recommendation letters or plan your revision, so you do not have to introduce yourself again every time.

This video shows how it works from start to finish (in Chinese):

https://github.com/user-attachments/assets/1e90ff61-a41f-491c-bcbf-82a0c7d57a04

## How to set it up

If you have already downloaded this repository, you can also open it with your agent and just say **"Set this up for me"**.

There is only one step you need to do yourself: create a token on the Canvas settings page and paste it into the web page that the agent opens. The settings page is at **https://oc.sjtu.edu.cn/profile/settings**

![Setup in six steps: open the folder and ask the agent to set it up, go to the Canvas settings page, create an access token, copy it, paste it back, and start asking](https://github.com/user-attachments/assets/63782acb-0ef9-44d2-9d8c-e31696d9a9ec)

The agent takes care of the rest. Courses in each new semester are connected automatically, so you do not need to set it up again. If you are not sure about any of the steps, this 50-second video shows the whole process (in Chinese):

https://github.com/user-attachments/assets/23d755e4-0bb6-4b57-a469-e90a511e248a

## Recommended context

We recommend connecting at least the context below, which is already enough for your agent to do a good job. Everything is stored on your computer as Markdown files, and you can add, remove or reorganize them however you like.

| Context | What it includes | How you get it |
|---|---|---|
| Courses | Assignments, announcements, slides, grading, lecture transcripts | Synced from Canvas automatically. The agent asks before downloading slides, and fetches transcripts when needed |
| Academic affairs | Course selection, exams, capstone design, scholarships | Synced from Canvas notices automatically |
| Degree | Degree requirements, majors, minors, Honor Code, academic calendar | Fetched from the GC website automatically |
| Overseas | Dual degree, GDP, exchange, winter programs | Fetched from the GC website automatically |
| Experience | Guides written by senior students | Fetched from GitHub automatically |
| You | Year, major, grades, what you are working on | Tell your agent once |
| Group chats and email | Last-minute changes, requirements given verbally | Forward them to your agent when you see them |

## Honor Code

Please follow the GC [Honor Code](https://gc.sjtu.edu.cn/academics/academic-integrity/honor-code/) when you use this project. These are the parts most relevant to using AI:

1. AI is allowed by default, but if your instructor has different requirements, follow the instructor. (§5)
2. Cite the work of others, and make sure that what you submit is your own work. (§4)
3. Slides, assignments and lecture recordings belong to the instructor. Use them only for your own study and do not share them. (§8)
4. Do not show your work to others while the course is running, and keep your drafts and working files until 90 days after the course ends. (§9)

This project does not submit assignments for you. When the agent is done, you check the work and submit it yourself.

## License

[MIT](LICENSE)
