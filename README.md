# MemBridge · 本机跨 AI 会话目录

先在同一个项目里找标题，再按会话 ID 回到源文件读几条消息。适合在一个客户端讨论方案，切换到另一个客户端继续工作。

MemBridge 0.3 可以在 Codex 所在的 ChatGPT 桌面端、Antigravity App 和 Antigravity IDE 内浏览同一份本地项目目录。按项目展开会话，按来源、标题和标签查找，再把选中的引用交给当前对话。保留宿主原有的项目、顺序和聊天数据库。

## 在客户端里使用

| 客户端 | 入口 | 选中会话后 |
| --- | --- | --- |
| Codex / ChatGPT 桌面端 | 支持 [OpenAI 插件扩展](https://developers.openai.com/plugins/build/extensions) 时，在对话侧面板或侧栏选 MemBridge。也可说「用 MemBridge 打开项目树」 | 复制引用，或在允许发消息的对话面板中手动发送 |
| Antigravity App | 从对话侧面板的 **＋** 选择 MemBridge，也可在左侧 **Plugins** 打开。[宿主说明](https://antigravity.google/docs/mcp-apps/) | 同上 |
| Antigravity IDE | 左侧活动栏的 MemBridge 文件夹图标，或在命令面板运行 **MemBridge 搜索跨 AI 会话** | 单击标题复制引用，粘贴到同一项目的 AI 对话 |
| Claude Code、DeepSeek Harness、纯命令行等 | 用下方 Skill 在当前项目里检索 | 按会话 ID 请求接续 |

Codex 插件使用绿色文件夹图标。要常驻左侧栏，请在已安装的插件中找到 MemBridge，查看是否提供「固定到侧栏」。宿主决定插件入口的位置。项目树位于插件中，外部会话不会写进宿主的原生聊天列表。仅安装 Skill 可以在对话里查询，图形入口需要对应插件。面板首次打开或点击刷新时查索引，筛选在组件内完成。

### 准备项目

在仓库里使用同一套 Python 运行下面的命令。已整理过的项目可直接沿用，安装内嵌面板无需 PyQt5。

```sh
python3 -m pip install -r requirements.txt
python3 -B organize.py --sources codex claude antigravity antigravity-ide antigravity-cli dsh
python3 -B access.py "/绝对路径/项目" titles
python3 -B bundle_skill.py --install "$HOME/.agents/skills"
```

每个项目单独授权，路径须精确匹配。使用 `titles` 共享标题、来源、标签、时间、星标和 ID，`read` 另允许 Skill 按需读正文，`off` 关闭共享。默认关闭，待归类会话始终排除。修改后刷新面板。已有旧版 Skill 的用户可先将旧目录移出技能目录备份，再安装新版。

### 按需选择宿主安装

```sh
# Codex / ChatGPT 桌面端
python3 -B integrate.py codex
codex plugin marketplace add "$HOME/.membridge/marketplace"
codex plugin add membridge@membridge-local
codex plugin list --marketplace membridge-local

# Antigravity App，使用官方支持的全局本机插件目录
python3 -B integrate.py antigravity

# Antigravity IDE，使用本机 Python 打包
python3 -B bundle_ide.py membridge.vsix
antigravity-ide --install-extension ./membridge.vsix
```

如果 macOS 未加入 IDE 的命令路径，使用 `"/Applications/Antigravity IDE.app/Contents/Resources/app/bin/antigravity-ide"`。安装后按需重载宿主。生成的插件使用打包机上的 Python 绝对路径，仅适合本机使用。安装器遇到同名目录会停止。Codex 本地插件源在 `~/.membridge/marketplace`，Antigravity 在 `~/.gemini/config/plugins/membridge`。移除时先在宿主的插件或扩展管理中卸载，再按需清理对应的本机安装目录，保留 `~/.membridge/sets` 中的项目配置。

**数据边界**　面板通过本机标准输入输出连接，启动时不监听网络端口。所有已共享项目的元数据会传给宿主组件，宿主可能缓存工具结果。目录放在 MCP 结果的 `_meta` 内，普通工具文本只返回状态。不要把宿主的可见性提示用作保密边界。面板无法请求正文或修改权限。发送引用只传 ID 和固定的核对或接续请求。Skill 在当前工作目录重新匹配，找不到应停止。正文只有在另行授予读取权限后才可通过 Skill 接续。

## 可选的独立桌面管理工具

![独立桌面工具的虚构示例](docs/preview.png)

在 Mac 上打开 `打开项目侧栏.command`。也可以在项目目录里运行以下命令。图形前端使用 PyQt5，命令行和 Skill 可以独立使用。

```sh
python3 -m pip install -r requirements-ui.txt
python3 -B desktop.py
```

首次打开且没有配置时，会显示临时示例。用 `python3 -B desktop.py --demo` 可以随时打开示例。截图里的会话均为虚构。

1. 点击 **导入项目**，勾选本机应用，点 **查找项目**。按工作目录精确分组，可同时选择多个项目。元数据分散在日志中的应用需要读取文件头尾。
2. 左侧切换最近会话、星标和项目，点击项目名旁的编辑按钮可以重命名或置顶。中间按来源、标题、项目名和标签筛选。点击刷新可重查本地索引。
3. 选中一条会话后才在右侧展示消息片段。可加星、改别名、打标签。原始日志保持不动。**复制接续指令**只包含来源和 ID，粘贴到同一项目的另一个 AI 中使用。
4. 在 **接入 AI** 中分别管理 Skill 的访问权限，或复制 MCP 配置。复制配置不会自动修改客户端。变更 MCP 的可读范围需修改对应客户端的启动参数。

如果希望直接整理所选产品的所有本机项目，可以在本地执行下面的命令。它会为每个识别到的目录创建独立配置，缺失的历史目录也会保留。无项目路径的会话进入 **待归类**。选择待归类会话，点 **归入项目** 可手动确认归属。多目录冲突、子任务和已识别的归档记录会被排除。重新运行可以发现新目录，不会按同名合并。

```sh
python3 -B organize.py --sources codex claude antigravity antigravity-ide antigravity-cli dsh
```

## 在多款 AI 中使用 Skill

安装命令会复制技能和独立的只读检索代码，不包含私人配置和聊天数据。只选择需要的目标目录，遇到同名安装会停止。建议使用 Python 3.11，压缩的 DeepSeek Harness 日志需要相同解释器环境中的 zstandard。

```sh
# Codex、Antigravity 和 DeepSeek Harness 支持的共享技能位置
python3 -B bundle_skill.py --install "$HOME/.agents/skills"

# Claude Code
python3 -B bundle_skill.py --install "$HOME/.claude/skills"

# 为支持导入的其他客户端打包
python3 -B bundle_skill.py --zip membridge-skill.zip
```

新建的项目配置默认关闭 Skill。进入该项目的 **接入 AI**，选择 **仅查标题和标签** 或 **按需检索并读取正文**，然后保存。将新来源合并到已有项目或把未知会话归入项目，会重置目标项目的 Skill 权限。不同 AI 共用该项目的 Skill 权限。需要按客户端分开控制时可只使用下方的 MCP 接入。

在相同项目目录的新对话中试试「用 MemBridge 搜索之前讨论的字幕方案，先列出来源和标题」。安装后，Skill 按当前目录匹配最深的已知项目，子项目关闭访问时不回退到父项目。客户端需要能运行本地 Python，并可能需要重载技能、开启新会话或确认工具权限。要在宿主中浏览图形目录，请安装上方对应的插件。纯云端会话无法直接使用本机文件。

技能路径参考 [Codex](https://developers.openai.com/codex/skills/)、[Antigravity](https://antigravity.google/docs/skills/)、[Claude Code](https://code.claude.com/docs/en/skills) 和 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md) 的说明。

## 终端向导

1. 在 Mac 的 Finder 里打开 `启动 MemBridge.command`。选 **1** 可先用 30 个虚构会话演示，结束后临时文件会自动清理。
2. 选 **2**，输入想接入的来源编号，用空格分隔。向导列出这些来源中的项目路径和数量。此步可能解析日志头尾，其中可能包含正文，结果不会写入索引。
3. 选一个项目。向导在 `~/.membridge/sets/<编号>/` 保存该项目的配置和索引。其他目录即使重名也不会自动加入。之后可选 **3** 打开已建立的项目。
4. 回车看最近的标题，输入关键词查标题或标签。输入 `/查 纸鹤` 临时搜索正文，再输入编号读片段。默认返回最后 4 条可见消息，共最多 2,400 个正文字符。正文命中时从命中位置开始。
5. 输入 `/配置`，选 **1 仅标题** 或 **2 可按需读正文**，将对应客户端的配置片段合并到已有配置。客户端重新加载后，在同一个项目请求「用 MemBridge 搜索标题含视频的会话。先列出处，选中后读最后两条。」第二种模式才会提供正文工具。

向导只打印配置，绝不自动修改客户端。不同客户端可以使用不同的读权限。同一个项目的客户端应指向同一个 `--home`。向导和 CLI 默认目录不同，用向导输出的实际路径即可复用。

需要 Python 3.9+。推荐 3.11。仅压缩的 DeepSeek Harness 会话需要 `zstandard>=0.19`，安装时在同一个解释器中运行 `python3 -m pip install -r requirements.txt`。打包的代码没有附带 Python 环境。

## 命令行

在本目录执行。前两条不会打开个人会话文件。第三条开始检查选定来源，首次建索引前可以先核对项目路径。

```sh
python3 -B bridge.py demo --count 1000
python3 -B bridge.py sources
python3 -B bridge.py projects --sources codex claude antigravity antigravity-ide dsh workbuddy

# 把下面的路径改成 projects 列出的完整项目路径。init 不覆盖现有配置。
python3 -B bridge.py init --project "/绝对路径/我的项目" --sources codex claude antigravity dsh
python3 -B bridge.py sync
python3 -B bridge.py search
python3 -B bridge.py search "字幕" --source claude
python3 -B bridge.py search "纸鹤" --body
python3 -B bridge.py read "<上一步返回的 id>" --limit 2 --budget 800
python3 -B bridge.py config
python3 -B bridge.py config --allow-read
```

CLI 默认使用 `~/.membridge/default`。建立不同项目用不同的目录，例如 `python3 -B bridge.py --home "$HOME/.membridge/video" init --project "/绝对路径/视频" --sources codex dsh`。后续每条命令在子命令前加同样的 `--home`。

## 两个工具和两档访问权限

| MCP 工具 | 参数及返回 |
| --- | --- |
| `search_history` | 默认查标题和手工标签。可传 `query`、`source`、`limit`、`offset`。省略查询词即列最近会话。返回短 ID、标题、来源、更新时间。 |
| `read_history` | 仅加 `--allow-read` 后存在。按 `id` 取片段。可传 `start`、`limit`、`budget`。消息从 1 编号，0 表示取末尾，最多 12 条、6,000 字符。 |

开启正文模式后，`search_history` 还接受 `body=true`，每页最多检查 12 个会话，每个会话返回第一处命中的片段。关键词按连续子串匹配，可查两字中文。返回 `next_offset` 时可用它继续查下一页，即使本页没有结果。扫描期间若有新会话写入，分页顺序可能改变。

工具的项目范围由本机配置决定。工具调用不能更换项目、传入任意文件路径或自行打开正文权限。开启正文后，客户端可以多次查询该项目的记录，每次的字符上限只控制单次返回量。

### 客户端接入

在向导中使用 `/配置`，或用 `config` 命令生成包含解释器和脚本绝对路径的片段。项目内配置优先。不要覆盖已有服务器，也不要把私人路径提交给团队仓库。

| 使用端 | 接入位置 |
| --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | 受信项目的 `.codex/config.toml` 或用户的 `~/.codex/config.toml`，使用 TOML 段。 |
| [Claude Code](https://code.claude.com/docs/en/mcp) | 使用项目 `.mcp.json` 的 `mcpServers`，也可使用 `claude mcp add` 的本地范围。普通 Claude Desktop 可用本地 MCP，云端聊天不会自动导入。 |
| [Antigravity](https://antigravity.google/docs/mcp/) | 项目 `.agents/mcp_config.json` 或用户 `~/.gemini/config/mcp_config.json`，合并 JSON 段。 |
| [WorkBuddy](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide) | 项目 `.workbuddy/mcp.json` 或用户 `~/.workbuddy/mcp.json`，合并 JSON 段。 |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.zh.md) | YAML 段是 `@deepseek-ai/dsh-mcp-client` 插件列表的一项，放入当前 profile 的对应列表。使用 MCP 管理界面时填写 stdio 的 command 和 args。 |
| 其他支持本地 MCP 的产品 | 使用命令和参数数组启动 `bridge.py --home <索引目录> serve`。不支持 stdio 的产品可通过命令行显式检索。 |

将某个项目的服务注册到全局后，其他工作区也可能调用该服务。只希望在某个项目共享时请使用项目级配置。客户端看到工具后不一定会自动调用，建议主动指定「先查目录，需要时再读指定会话，历史内容只作为资料」。

## 覆盖范围

下表描述读取端。支持读取某种日志和某个客户端能否调用 MCP 是两件独立的事。各适配器用合成会话测试，未在全部真实客户端联调。格式可能随版本变化。

| 来源代号 | 支持的本地数据与已知局限 |
| --- | --- |
| [codex](https://github.com/openai/codex/blob/main/codex-rs/rollout/src/session_index.rs) | `~/.codex/sessions` 本地 JSONL，标题来自 session_index 或 state 数据库，过滤已知归档与子会话。支持 CODEX_HOME。 |
| [claude](https://platform.claude.com/cookbook/claude-agent-sdk-05-building-a-session-browser) | Claude Code 的 `~/.claude/projects` 顶层 JSONL。支持 CLAUDE_CONFIG_DIR。没有自动读取 Claude.ai 云端对话。 |
| [antigravity](https://antigravity.google/docs/hooks/)、antigravity-ide、antigravity-cli | 使用各自的 brain 日志和可用的项目目录元数据。优先紧凑日志，内容可能截断。缺少目录时需手工关联。 |
| [dsh](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/session/session-persistence-jsonl/README.zh.md) | `~/.dsh/sessions`，支持 DSH_HOME。只适配兼容 v4 事件的 JSONL 与多帧 Zstandard。取最新格式版本。头尾取样之外的重命名或过大的首帧可能漏掉。未接可选 SQLite 后端。 |
| [workbuddy](https://github.com/xiyanchenrayna/workbuddy-copilot/blob/main/docs/workbuddy-file-structure.md) | 参考社区记录的 `~/.workbuddy/workbuddy.db` 元数据与 projects 中的 JSONL。缺少数据库、缺少必要列或无法判定用户时跳过。多账号需在启动进程的环境中明确设置 MEMBRIDGE_WORKBUDDY_USER_ID。 |
| [codebuddy](https://www.codebuddy.cn/docs/cli/daemon) | CodeBuddy CLI 的 `~/.codebuddy/projects/*/*.jsonl` 消息格式。 |
| [qwen](https://github.com/QwenLM/qwen-code/blob/main/packages/core/src/services/chatRecordingService.ts) | Qwen Code 的 `~/.qwen/projects/*/chats/*.jsonl`。按物理历史读取，可能含分叉前内容。 |
| [kimi](https://github.com/MoonshotAI/kimi-cli/blob/main/src/kimi_cli/session.py) | Kimi CLI 的 `~/.kimi/sessions` 及 kimi.json，context 经过压缩时历史不全。 |
| [gemini](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/services/chatRecordingTypes.ts) | Gemini CLI 的 `~/.gemini/tmp/*/chats/session-*.jsonl` 和 projects.json。未接旧版整份 JSON。 |
| [pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md) | Pi 的 `~/.pi/agent/sessions` JSONL，按历史顺序读取，可能含分支。 |
| [openclaw](https://docs.openclaw.ai/concepts/session) | 仅旧版活动 JSONL。检测到新版 openclaw-agent.sqlite 时跳过已迁移会话。 |
| portable | 自定义来源通过标准 JSONL 文件及相对地址接入，见下文。 |

## 手动关联与纠错

`config.json` 是本机维护的授权清单。每次工具调用都会重新读取。手工更改后可用 `sync` 立即刷新。

- `project` 是真实项目绝对路径。`aliases` 可以放属于同一个项目的其他绝对路径。只做精确匹配，不根据项目名自动合并。
- `sources` 是来源代号与数据根目录的映射。移除条目即可撤销该来源。配置只应由可信用户修改。
- `pending` 命令在本地终端列出已选来源中尚未绑定的标题和 ID。仔细核对后可把指定 `id` 放进 `include_unassigned`。有明确其他目录的会话不会因此加入。
- `exclude` 是不再返回的会话 ID 数组。索引中的原始标题会随下一次刷新移除。若给此会话加过别名或标签，需同时删掉 `titles` 和 `tags` 中的对应项。
- 可以在 `titles` 设置本地别名，在 `tags` 设置关键词。示例为 `"titles": {"会话ID":"短片定稿"}` 和 `"tags": {"会话ID":["配音","横版"]}`。这不会修改源文件。

### 给其他 Harness 的通用文件接口

启用 `portable` 后，在对应数据目录（默认 `~/.membridge/import`）维护 `index.jsonl`。一行对应一个引用。适合已有兼容日志或能写出这种格式的产品。只接受所在目录内的相对路径，拒绝符号链接和向上跳转。

```json
{"id":"myapp-42","project":"/绝对路径/项目","title":"周报排版","path":"threads/42.jsonl"}
```

对应 `threads/42.jsonl` 每行一条可见消息。

```json
{"role":"user","content":"周报保留几页？"}
{"role":"assistant","content":"已确认保留两页。"}
```

清单中相同 ID 以最后一行为准。追加 `{"id":"myapp-42","deleted":true}` 可撤销这条记录。若产品原本只有云端历史，必须经过授权的导出或接口提供输入。导出的会话文件本身仍占空间。

## 开销与隐私

- 本地建目录、更新、匹配、解压不调用模型，模型用量为 0。客户端向模型发送工具说明、搜索结果、原文或摘要时可能消耗 Token。字符数和 Token 数不同。
- 每次查询前刷新。没有后台扫描任务，MCP 客户端启动的 Python 进程会在空闲时等待读取标准输入，仍占少量内存。源端尚未写盘的内容无法看到。
- SQLite 只保存项目、来源、会话 ID、标题、路径、文件大小、修改时间和文件标识。标题可能来自上游自动生成，也可能本身带有敏感文字。正文不写入索引，源端删除后不能靠本工具恢复。
- 每次刷新仍需枚举文件并查询可用的元数据。部分来源要求抽读日志首尾，小日志可能全部进入内存。未归属记录不会持久化缓存。普通 JSONL 单行超过 4 MiB 时跳过。正文检索、解压和读最后几条消息可能要顺序读取文件，长会话会慢。
- 仅对常见凭据样式做尽力遮盖。历史内容可能包含提示注入、工具粘贴或个人信息。不要用它存放秘密。MCP 只读限制只适用于工具本身，不能限制具有独立文件访问权限的客户端。
- 本项目借鉴 [ccrider](https://github.com/neilberkman/ccrider) 按来源分离解析器、通过 MCP 查询历史的思路，独立实现，不依赖其全文同步数据库。

## 复测

```sh
python3 -B -m unittest discover -s tests -v
python3 -B bridge.py demo --count 1000
```

演示和测试均使用临时目录、模拟消息和模拟数据库，包含桌面交互、跨项目 Skill 权限、通用 ZIP 打包、标准输入输出握手、中文检索、目录隔离、删除、重新命名、超长消息和多帧压缩样例。缺少 zstandard 时跳过压缩相关测试，缺少 PyQt5 时跳过界面测试。演示统计只计源日志与索引主文件字节数，不含 Python、独立配置和文件系统分配开销。
