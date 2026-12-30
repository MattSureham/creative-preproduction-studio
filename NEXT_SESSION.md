# 交给下一次本地 Codex 会话

在项目根目录打开本文件。只有用户明确要求开始新批次才运行 `new`。本文件本身不启动任务。全程用中文。先读对应的 brief 和本机 Git 状态。创作从本批新设定开始，不借用其他项目、私人记录、真人或既有 IP。

## 接续到 003

最后一卷见[无声动作喜剧交付报告](STUDIO_003.md)。`batch/003-silent-comedy` 基于 `batch/002-sill` 的 `1b49588`，交付后按用户要求收录于公开的 `main` 分支。先核对当前 Git 分支和工作区，再查 `python3 run.py status 003`、`python3 run.py check 003`。`resume 003` 只核对封存版，不会重新生图或写入个人意见。

`003` 的 `clock.mode` 为 `untimed`。后续按新委托显式选择 `--no-deadline`，不改旧钟。三类分演规则和上游挂接只适用于启用选角表的项目。定妆图来自 `002` 的临时工作清单，图像、角色和故事都需独立的人工决定。不自动继承试读意见或本集假设。保留两批相对路径。固定入口是 [003 快照](snapshots/003-review.html)。

## 两种制作流程

下文的 100 次、5 小时与 `.shots` 适用于首辑的静帧预演流程。`002` 是独立漫画批次，时钟、输入格式、分支隔离、正式资料引用与交接见 [漫画制作与审阅](COMICS.md)。先读 `python3 run.py status 002` 和 `python3 run.py check 002` 的结果。新委托如需续作请用 `new-comic`，不要动已封存的原件。两种流程都不得代替人给出决定。

## 已有批次 · 以下以 001 为例

```sh
open index.html
python3 run.py resume 001
```

`resume` 校验并恢复本地状态，不会生图。返回 COMPLETE、PARTIAL 或 BLOCKED 且已有 `sealed.json` 时只读，等待人工审阅。不能为了补图移动 T0，也不要重新开同名任务。跨过停止点的活动批次只准做时间表内允许的事项。状态为 unknown 时，先按请求序号、提示词、时间和已有工具回执查找同一张原件，禁止重发探测。

## 确有新委托时

这里的 `新ID` 应换成未用过的 ASCII 编号，`brief.md` 为用户指定的新委托。命令示例中的 `demo` 不随仓库创建。

```sh
git status --short --branch
git remote
git switch -c batch/demo
python3 run.py new demo brief.md
python3 run.py resume demo
```

新批次目录包含原委托、时钟、清单、素材和剧本目录。同编号同内容重跑不会重置时间。同编号换委托会被拒绝。先把人物、世界、故事编号写到 `project.json` 的 `scope`。在 `cast/` 和 `stories/` 写入独立 JSON，每案还需同名 `.shots`。可参考 001 的字段结构，内容请根据新委托另写。项目名称、概述、版次、色彩与角色道具保持可替换。每次保存一项后运行 `resume`，让范围和审阅索引落盘。遇到新回执刚好在刷新期间入库的情况，`check` 的 `index_current` 会变为 `false`，再运行 `publish` 后复核即可。

故事 ID 采用字母或数字，镜号由故事 ID、连字符与两位序号组成，人物图号同理。`frames` 列出要生成关键帧的镜号数字。需要跨镜比较时，可选填 `pair` 的两个镜号及文字说明。`studies` 可给文字镜头单独关联一张角色稿和用途，保持镜号与实际生图任务分开。修订原图另起版本，`project.json` 的 `display` 可把镜号映射到首屏展示的候选图号，不写入任何人工意见。

## 一次生图只做一件事

仅允许当前已登录 ChatGPT 会话可用的内置 $imagegen。工作流无生图接口、无需密钥，不得使用其他模型、下载素材或付费 API。先确认本会话确有 `image_gen__imagegen` 且只发一张。首个探测也用有价值的角色定妆。只检查工具列表不消耗图像请求。

1. 保存实际要发的 UTF-8 纯文本提示词到 `batches/demo/inputs/C01-01.txt`。准备好后执行 `python3 run.py plan demo C01-01`。若有参考，在编号后按顺序追加已登记的图号。先在会话中看过本地参考原图，保持顺序。需要改稿时用原编号加 `_r2` 或 `_r3` 并列出原图引用，旧文件永不覆盖。
2. 运行 `python3 run.py status demo`。核对工具已就绪、无不明回执、时钟、额度和下一项。只有马上能发图时才运行 `python3 run.py claim demo C01-01`，这一步先扣一次额度。失败或中断也不回退。请求号来自其输出。不要在多处调用 claim。
3. 把输出中的原提示词交给内置工具，`transparent_background=false`。有本地引用时将 `references` 按项目根解析为绝对路径传给 `referenced_image_paths`。没有引用时省略。单次等待不超过输出允许时间和 120 秒，长操作返回核时。仅有内置会话能做这一步。
4. 用实际回执替换示例序号、原始文件和返回时间，执行 `python3 run.py ingest demo 1 "原始文件" --returned "UTC时间"`。原图按字节复制、完整解码、登记尺寸和 SHA-256。手动核图后把用途、所见、一致性或瑕疵三段写成 `notes.json` 里以图号为键的数组。未返回字段保持 unknown，不推测工具版本或 seed。
5. 确知失败才用 `python3 run.py failed demo 1 "脱敏短因"`。缺工具、额度、权限等限制须加 `--hold`，停止无效尝试，保留未发清单并继续可独立完成的内容。若工具在预检阶段就缺失，完全不要 claim。未知状态一律保留，用同一序号导入原件即可恢复。每个基础图号连同修改和失败最多 3 次，整批最多 100 次。
6. 执行 `python3 run.py publish demo` 并在浏览器重载。页面的批次选择器可切换已发布批次。不要替用户写审阅意见、通过或归档。非生图最小工作用 `python3 run.py unit demo complete A-09 --scope A` 登记，完成后用 `python3 run.py unit demo done A-09`。扩展范围用 `new` 模式。一次只挂一项。

## 收束

从 T0 起 210 分钟冻结新增范围，第一次跨界检查时保存 freeze 快照。240 分钟停止新派发和重试，撤销待派，只收当时已经在途的一件。285 分钟放弃未完项，295 分钟为正常退出目标，300 分钟绝对停止。用户更短的约束优先。没有守护程序或定时唤醒，只有正在运行的会话负责观察截止点。

```sh
python3 run.py check demo
python3 run.py close demo COMPLETE "完成检查，等待人工审阅"
```

有缺口则改用 PARTIAL 或 BLOCKED 并说明。封存前检查工作树，按文件小步提交。只向经核实属于本项目且为 PRIVATE 的正确目标推送，核对远端分支与本地 HEAD。不要提交个人路径、回执原文、密钥、缓存和私人意见。
