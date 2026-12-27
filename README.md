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

<p align="center"><b>中文</b> | <a href="README.en.md">English</a></p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#接上之后你可以直接问">可以问什么</a> ·
  <a href="#如何配置">如何配置</a> ·
  <a href="#建议接上的-context">建议接上的 context</a> ·
  <a href="#honor-code">Honor Code</a>
</p>

面对本科阶段要求清晰、答案明确的课程任务，限制你的 agent 输出质量的早已不是模型能力，而是你是否将所有 context 跟你的 agent 对齐。

写代码、读论文、做 PPT，其实模型都能胜任。输出质量不高，往往是因为没人告诉它：老师的要求散在课堂上、课件里、作业里，还有群里刚发的那条消息。

所以我们把 GC 本科四年的 context 全部接给你的 agent，包括课程、教务、培养方案和海外项目。你只需要配置一次，从选课到毕业，所有 context 都会保存在你本地的一个文件夹里，不管你用哪个 agent 都可以读取。

![动图：课程、教务、规则、海外项目、成绩、消息和同学经验汇进本地工作区，agent 汇总、核对、执行、检查，成果送回给你审批](https://github.com/user-attachments/assets/8b05ccb8-9b59-4e91-9943-9f8f96f7a60f)

## Quick Start

**交给 agent 配置（推荐）**：把下面这句话发给 Claude、Codex 或者你平时习惯用的 agent，它会自己下载并完成配置。

```text
帮我下载 https://github.com/turingw1/global-context ，然后按照里面的 AGENTS.md 完成配置。
```

**自己运行一条命令**：需要提前装好 Git 和 Python 3.9 以上的版本。Mac 在终端里运行：

```bash
git clone https://github.com/turingw1/global-context && \
  python3 global-context/tools/setup.py --wait 600
```

Windows 在 PowerShell 里运行：

```powershell
git clone https://github.com/turingw1/global-context; py global-context/tools/setup.py --wait 600
```

两种方式都会弹出一个网页，你按照上面的提示去 Canvas 创建一个 token 贴进去就可以了。配置完成之后，用你的 agent 打开 `~/GC/manager` 这个文件夹，就可以直接开始问。

## 接上之后，你可以直接问

- **“上周四没去上课，错过什么了？”** agent 会看完整节课的回放和课件，再对照群里的通知，告诉你需要补哪些内容、什么时候截止。
- **“按老师的模版，给期中 pre 起个初稿。”** 它会先找到老师给的模版和课上提过的要求，然后再开始动手做。
- **“我还差多少学分？”** 根据你这一级的培养方案算清楚还差哪些课，顺便帮你把剩下几个学期排好。
- **“去 UMich，双学位还是 GDP？”** 结合你现在的年级，比较两个项目的申请门槛、时间和需要准备的材料。
- **“JOJ 为什么是零分？”** 把评测日志和作业要求放在一起看，找到出错的原因并改好。
- **“还有什么 ddl？”** 把所有课的截止时间整理成一张表，最急的放在最前面。

写简历、找推荐信、排复习计划的时候，用的也是同一份 context，你不需要每次都重新介绍一遍自己。

完整的使用过程可以看这个视频：

https://github.com/user-attachments/assets/1e90ff61-a41f-491c-bcbf-82a0c7d57a04

## 如何配置

如果你已经把这个仓库下载下来了，也可以直接用 agent 打开它，然后说一句 **“帮我配置”** 就可以了。

整个过程中需要你自己动手的只有一步：去 Canvas 的设置页面创建一个 token，然后贴进 agent 弹出来的网页里。设置页面的地址是：**https://oc.sjtu.edu.cn/profile/settings**

![配置六步：打开说帮我配置，点进 Canvas 设置页，创建访问许可证，复制 token，贴回来，直接问](https://github.com/user-attachments/assets/63782acb-0ef9-44d2-9d8c-e31696d9a9ec)

剩下的步骤 agent 会自己完成，以后每个新学期的课也会自动接上，不需要重新配置。如果中间哪一步不确定，可以看下面这段 50 秒的完整演示：

https://github.com/user-attachments/assets/23d755e4-0bb6-4b57-a469-e90a511e248a

## 建议接上的 context

我们建议至少把下面这些 context 接上，这样 agent 的输出就已经很好了。它们都是保存在你本地的 Markdown 文件，你可以按照自己的习惯增加、删除或者重新整理。

| Context | 包含什么 | 怎么获取 |
|---|---|---|
| 课程 | 作业、公告、课件、评分、课堂回放字幕 | 从 Canvas 自动同步。课件会先问你要不要下载，回放字幕用到时再取 |
| 教务 | 选课、考试、毕设、奖学金 | 从 Canvas 通知自动同步 |
| 培养 | 培养方案、专业、辅修、Honor Code、校历 | 从学院官网自动获取 |
| 海外 | 双学位、GDP、交换、冬季项目 | 从学院官网自动获取 |
| 经验 | 学长学姐写的指南 | 从 GitHub 自动获取 |
| 你自己 | 年级、专业、成绩、最近在忙什么 | 你告诉 agent 一次就行 |
| 群聊和邮件 | 临时改动、口头要求 | 你看到之后转发给 agent |

## Honor Code

使用这个项目的时候，请遵守 GC 的 [Honor Code](https://gc.sjtu.edu.cn/academics/academic-integrity/honor-code/)，其中跟 AI 使用关系最大的是这几条：

1. 默认情况下可以使用 AI，但是如果老师有另外的要求，以老师的要求为准。（§5）
2. 引用别人的内容需要注明出处，最后交上去的必须是你自己的工作。（§4）
3. 课件、作业题和课堂录像都归老师所有，只能自己学习用，不要传给别人。（§8）
4. 修课期间不要把自己的作业给别人看，过程文件需要保留到课程结束后 90 天。（§9）

这个项目不会替你提交作业，agent 做完之后需要你自己检查，然后由你自己提交。

## License

[MIT](LICENSE)
