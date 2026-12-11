# 我的空间

登录后，在「我的资源 → 我的空间」新建空间。可以上传 CSV、Excel、Parquet、脚本和其他文件，再用自然语言描述任务。页面显示待办、文件操作和命令退出码。工作区支持文本和图片预览及下载。回复中引用的工作区图片会显示在对话里，点击可以放大。重新打开空间可以继续对话。

例如，上传 `measurements.csv` 后，可以发送「按产线汇总温度和压力，找出缺失值，生成可复用 Python 脚本、趋势图和汇总 CSV，并实际运行脚本验证结果」。上传文件出现在 `/workspace/inputs`，生成的文件默认写入 `/workspace/outputs`。

## 专家、对话和技能

进入「我的空间 → 专家」，从内置或市场模板创建专家，也可以新建自定义专家。「内置专家」提供只读详情，点击「创建到我的专家」即可创建个人副本。在「我的专家」编辑个人专家时，可以管理以下配置。

- **提示词文件**。在 `SOUL.md` 编辑角色身份和风格，在 `AGENTS.md` 编辑行动指南。对话会将两份文件的内容传给主专家。
- **技能列表**。在专家配置里选择「我的技能」或「内置技能」，供这位专家的对话和定时任务使用。
- **子智能体列表**。从已上架的角色中按分类或关键词选择，添加后可编辑 `agents/<id>.md`。主专家会按任务需要调用配置的子智能体，分工和结果显示在执行记录中。子智能体默认只读，写入和执行需要主专家与该子智能体均有相应权限。
- **知识库列表**。从「我的知识」或「内置知识」添加知识库。保存后，专家从下一轮起可以检索所选知识库中已索引的文件。

创建后进入「我的专家」。点击「对话」会打开该专家最近的会话，首次点击时创建会话。「新建对话」会开启同一专家的独立工作空间。每个对话单独保存历史、文件和沙箱会话，可从左侧「历史工作」继续。专家配置保存在账号下，每轮作为只读虚拟文件映射到 `/expert/`。可运行的技能通过 `/skills/` 按需加载。

「我的专家」卡片的三点菜单可管理技能、子智能体、知识库和工具。工具开关从下一轮任务起生效，沙箱执行权限由专家设置统一控制。

在专家对话中输入 `/`，可以选择该专家已配置的技能或知识库。输入 `@` 可以指定已配置的子智能体。可继续键入关键词，用方向键浏览，按 Enter 或 Tab 选中。把任务和选中的标签一起发送后，专家会按指定配置处理本轮请求，标签会保留在这条消息中。

「工具 → 网页与浏览器」提供「抓取网页」和「使用浏览器」。抓取可取得网页正文和 Markdown。浏览器可打开网页、读取页面元素、点击、输入、滚动、切换标签和截图。每个空间 ID 在首次使用浏览器时启动自己的 Chromium，后续轮次复用标签页、Cookie、本地存储和缓存。会话重置、服务重载或空闲回收时清理浏览器进程和临时目录。空闲时限沿用 `WORKSPACE_SANDBOX_IDLE_SECONDS`，默认 30 分钟。开启工作区写入权限时，截图会保存到对应空间的产物中。

浏览器为网页导航留出 60 秒。可交互元素尚未出现且页面仍在加载，或页面暂无可见内容时，`dom_tree` 会等待最多 8 秒。遇到页面脚本、样式等资源加载问题时，工具结果会附上 `resource_errors`。

`browser_use` 的动作参考了 Octop Browser 和 Octop Harness。用 `dom_tree` 可以按文字查找控件，也可以选 `minimal`、`interactive`、`full`、`structured` 四种输出。交互支持坐标点击、按键、滚动、悬停、输入、替换和原生下拉选择。`wait` 可同时等 URL、文字和 CSS 条件，`wait_for` 可等元素显示、隐藏或可点击。点击被遮挡时会返回遮挡元素，短时页面提示会保留在 `feedback`。

`eval_js` 在当前 HTTP(S) 标签页里执行 JavaScript，支持异步结果，可用于读取页面结构或合并相关的网页操作。返回值有体积和时间上限。工具会附上耗时和最近 20 次动作结果。已打开的同地址标签页可以复用，`new_tab` 支持 `force_new`。调用 `close_session` 时可用 `kill=true` 关闭进程并保留会话资料，或用 `kill=false` 保留浏览器。

截图支持视口、全页和指定元素裁剪，按工作区写入权限保存到 `outputs/`。视觉模型可以直接查看截图。任务调用浏览器后可用 256 轮工具预算，通过 `WORKSPACE_BROWSER_TOOL_ROUND_LIMIT` 调整。 [Octop Browser 1.0.0](https://pypi.org/project/octop-browser/1.0.0/)

`read_file` 可读取工作区的 PNG、JPEG、WebP 和 GIF。图片由沙箱生成视觉预览，保留原图供下载。预览参考 Octop 的 2 MiB 字节预算和长边处理，超出时按比例缩小。工具记录保存路径，图像只附在接下来的模型请求中。一次请求最多附带四张预览。文本文件可以继续用 `offset` 和 `limit` 分页读取。[Deep Agents 多模态文档](https://docs.langchain.com/oss/python/deepagents/multimodal)

可从对话输入框的回形针选择图片，也可粘贴截图。发送时原图存入当前空间，消息和历史记录保存附件路径。图像在第一次请求模型时直接随消息送出。每次最多附带四张，超出的图片以工作区路径提供。预览复用 Octop 的 2 MiB 预算和长边处理，大图可转换为 JPEG，符合预算的透明 PNG 保留透明度。后续对话从历史读取附件路径和回答。[Octop MIT 许可证](OCTOP.LICENSE)

模型能力默认从 LangChain 的模型资料读取。自建接口可用 `WORKSPACE_MODEL_IMAGE_INPUTS=1` 或 `0` 声明图像输入能力，旧的 `WORKSPACE_BROWSER_IMAGE_INPUTS` 仍可作为兼容配置。主模型只处理文本时，可在同一模型接口设置 `WORKSPACE_VISION_MODEL_NAME`，由支持图像和工具调用的模型处理附带图片的请求。视觉模型均未配置时，模型会收到文件路径和提示。

Chromium 安装在 `workspace-backend` 镜像里，浏览器进程在该容器内运行。浏览器通过回环 SOCKS 连接访问服务端可达的公网和内网 HTTP/HTTPS 站点。连接发起前校验目标 IP 和 80/443 端口，并拦截回环、链路本地等保留地址。这个连接只转发字节流，Chromium 自己处理 HTTP 压缩、连接复用和缓存。

Linux 容器内，各浏览器以独立的非 root 用户运行。Landlock 限制文件访问，浏览器各自写入自己的资料目录，并只读共享系统库和字体。宿主需要支持非特权用户命名空间和 Landlock。Compose 的 seccomp 配置基于 Moby 的默认配置，放行 Chromium 所需的用户、PID 和网络命名空间操作。 [Moby seccomp 默认配置](https://github.com/moby/profiles/blob/seccomp/v0.1.0/seccomp/default.json) · [Apache 2.0 许可证](../docker/workspace-chromium-seccomp.LICENSE)

升级时执行 `docker compose build workspace-backend`，然后执行 `docker compose up -d --no-deps workspace-backend`。构建时可用 `PIP_INDEX_URL` 和 `WORKSPACE_BROWSER_DEBIAN_MIRROR` 指定可访问的包源。

专家缺少信息时，可以用「向你提问」在对话里显示选项或文本输入。等待期间可在「工作区文件」上传材料，提交回答后从当前中断点继续，新上传的文件会同步到沙箱。按下停止后，再在同一对话发消息会带上原请求、已返回的工具结果和已保存的文件。

会话沿用 Octop 的固定 `thread_id` 和 SQLite checkpoint。任务 ID 单独用于执行记录和授权。图状态保存在工作区数据库旁的 `workspace.checkpoints.sqlite3`。服务重启后，同一对话的新任务继续读取已保存的上下文。首次接入 checkpoint 的旧对话从最近六条历史任务恢复，包含已停止和失败的任务。长对话由 Deep Agents 自动摘要，归档存于线程状态。自建模型可通过 `WORKSPACE_MODEL_CONTEXT_TOKENS` 声明输入窗口大小。[LangGraph 状态持久化](https://docs.langchain.com/oss/python/langgraph/persistence)

每个账号的「我的专家」默认包含「小时 · 通用助手」。每次点「新建空间」都会为小时创建一个独立对话。小时可以直接回答问题，按需要查看工作区文件、运行脚本、生成图表和报告。默认配置含「工业时序平台助手」技能和只读的「通用子智能体」。上传数据后，可发送「检查时序数据的采样频率、缺失和趋势，生成统计摘要和趋势图」。已有对话和文件可以从「历史工作」打开。

「不良品类型分析专家」将一次合格 NG 取数交给「NG 数据查询员」。子智能体用 `execute` 运行「NG 基础取数与统计」技能包中的 `scripts/ng_summary.py`，调用现有 BI 查询接口，汇总不良数量、类型占比和日趋势。首次执行命令时，技能包同步到沙箱的 `/tmp/deepagents/skills/`。可在专聊里发送「查询金寨三期最近 7 天的一次合格 NG 数量，列出前五种不良并按天汇总」。

「BI 分析专家」可以从「内置专家」创建。主专家确认基地和查询条件，按业务领域派工给制造、品质、成本或设备子智能体。四个子智能体继承专家上的「生产 BI 取数与筛选确认」技能，用 `execute` 运行同一份 `scripts/query_bi.py`。查询按工厂和领域发送给现有 `/api/bi/query`。筛选确认沿用准备阶段的 BI 会话，慢查询按当前步骤返回的编号轮询。可以发送「查询芜湖一期本月各设备的 OEE，按 OEE 排序」测试派工。

服务启动时会将已安装的四种旧内置 BI 专家合并到「BI 分析专家」。原有对话和文件仍在各自空间，可从「历史工作」继续。团队配置中选中的旧专家也会替换为统一入口。

专家的 `AGENTS.md` 定义能力介绍、范围澄清和实际执行的流程。技能脚本负责工厂映射、确认筛选、数据统计与结果展示。Workspace 按专家配置装配同一套对话和执行流程。

「我的专家」支持创建、编辑和发布专家。专家市场供平台账号搜索、查看和安装已发布的模板。发布保存名称、描述、提示词文件、技能、子智能体、欢迎语、示例和权限偏好的快照。安装会复制模板到安装者的账号，沙箱写入与执行由安装者选择。原作者可更新或下架市场版本，已安装的副本保持各自的配置。

## 团队协作

从「历史工作」打开原有协作空间后，可在「专家 → 我的团队」管理参与分工的专家。「协作设置」按空间保存执行方式、已选专家和空间说明。空间说明会传给协调者和获派任务的专家，技能按各专家的配置加载。

- **自动**按任务复杂度决定是否派工，适合日常对话和执行。
- **独立执行**由工作空间智能体直接完成任务。
- **专家协作**从派工开始。协调者可以并行询问多个只读专家，再根据结果安排脚本执行、复核和交付。任务整体由协调者总结。

协作专家以子智能体运行，各自使用独立上下文和所选工具权限。在协作请求里用 `@专家名` 提示协调者优先考虑指定角色。

展开一轮对话的「执行记录」，可查看每次派工的说明、状态、专家结果和工具记录。协调者先为每位专家组织独立任务说明。只读任务最多同时执行 3 个，同一专家的派工串行。需要在沙箱写入或执行的分工独占该空间的执行权限。每轮最多派工 6 次，各自使用独立的模型上下文和工具轮数预算。停止任务时，协调者和本轮尚未结束的专家一起停止，已提交的工作区快照保留。

专家的创建、会话和发布流程参考 Octop。通用工作空间、专家专聊和受派工的子智能体统一通过 `create_deep_agent()` 建图。派工使用 Deep Agents 原生 `task`，每轮按专家配置装配技能、可用工具和派工名单。可见进度和结果随任务记录保存，账户、沙箱生命周期和文件快照由 Workspace 服务负责。[Octop AgentTeams 设计](https://github.com/TencentCloud/Octop/blob/main/docs/expert-teams.md) · [Deep Agents 子智能体](https://docs.langchain.com/oss/python/deepagents/subagents)

## 技能库

「我的空间 → 技能」提供「我的技能」「内置技能」和「技能市场」。在「我的技能」导入或更新技能包。包内可保存 `scripts/`、`references/`、模板和许可证，用户可查看说明、文件列表和下载 ZIP。平台内置技能来自 `workspace_app/library/curated/skills/<id>/`。

「导入技能」支持单个 Markdown、文件夹或 ZIP。技能包需要带 `name`、`description` 及正文的 `SKILL.md`，其中 `description` 最长 4096 个字符。整包最多 2048 个文件，包含 `SKILL.md`，总大小限 64 MiB。导入时按当前账号中的 `name` 查重。在「我的技能」点「编辑」，或展开专家技能列表中的个人技能，可逐个编辑 `SKILL.md`、脚本和其他 UTF-8 文本文件。保存时沿用 `name`，各引用专家会在下一次任务中加载新版。二进制文件可下载原文件。

在「内置技能」点击「创建到我的技能」可复制技能说明和配套文件。创建后在个人技能卡片上编辑。再次从同一内置技能进入时会打开已有副本。内置技能的运行连接由平台按来源提供。

从专家卡片的「技能」入口添加「我的技能」或「内置技能」。同一个个人技能包可由多位专家使用，修改会在下一次任务加载。对话和自动化共用专家的技能设置。Deep Agents 从只读的 `/skills/` 加载技能，配套文件在运行沙箱命令时同步到 `/tmp/deepagents/skills/`。 [Deep Agents 技能](https://docs.langchain.com/oss/python/deepagents/skills)

发布技能或专家时，市场版本保留完整的自定义技能包快照。安装会创建账号下的副本。原先在不同对话导入的技能包会汇入「我的技能」，可以在专家的技能列表里选用。

## 知识库

在「我的空间 → 知识库」新建知识库并上传文件。服务后台提取文本、切分并建立索引，文件列表显示索引状态和失败原因。支持 TXT、Markdown、CSV、TSV、JSON、JSONL、YAML、RST、HTML、带文本层的 PDF、DOCX、XLSX 和 PPTX，单文件大小上限 20 MiB。

- 「我的知识」包含本账号的自建库和从市场安装的版本。自建库由所属账号管理，其他账号可从知识市场安装已发布的版本。
- 「内置知识」展示平台配置指定的 Milvus 集合。集合配置留空时，内置目录为空。
- 「知识市场」包含主动发布的知识库版本。发布要求库内文件已完成索引。安装后可以在专家设置中选用。发布者可更新发布或下架，之前安装的只读版本继续可用。

专家初始未选用任何知识库。通过专家卡片的三点菜单进入「知识库」并保存选择。专家检索所选库时会获得片段及来源。发布专家模板后，安装者可自行配置其知识库。

工作区数据库保存知识库与文件的关联、归属、索引状态、原文件和安装记录。所有自建库的片段及 1024 维向量写入 Milvus `time_series_agent` 数据库下的 `workspace_knowledge_chunks_v1`。检索时，后端从专家选用的个人库解析出该账号可访问的已索引文件 ID，并以 `document_id in [...]` 限定 Milvus 的搜索范围。市场版本和安装副本引用发布时的文件索引，最后一个引用移除后，后台回收原文件和向量。

内置库按配置的集合搜索。配置后，该集合的片段可供平台账号在专家中选用。集合位于同一个 Milvus 数据库，需包含 `text` 文本字段及使用相同 embedding 模型生成的 `embedding` 向量字段（`FloatVector`，1024 维，余弦相似度）。

连接参数由 `workspace_app/.env` 或工作空间后端的环境变量提供。

| 变量 | 值 |
| --- | --- |
| `WORKSPACE_MILVUS_URL` | Milvus REST 直连地址，如 `http://milvus:19530` |
| `WORKSPACE_MILVUS_DB` | 默认 `time_series_agent` |
| `WORKSPACE_MILVUS_TOKEN` | 启用认证时使用 `用户名:密码` |
| `WORKSPACE_MILVUS_COLLECTION` | 默认 `workspace_knowledge_chunks_v1` |
| `WORKSPACE_BUILTIN_KNOWLEDGE_COLLECTIONS` | 逗号分隔的内置集合名称，默认留空。个人库使用的集合不能配置为内置库。 |
| `WORKSPACE_EMBEDDING_URL` | OpenAI 兼容服务的基础地址，包含 `/v1` |
| `WORKSPACE_EMBEDDING_MODEL` | 默认 `bge-large-zh-v1.5`，向量维度 1024 |
| `WORKSPACE_EMBEDDING_API_KEY` | embedding 服务要求认证时填写 |

## 按任务安装 Python 依赖

可以直接告诉智能体「用 ruptures 检测时序变点，安装所需依赖后实际运行脚本」。智能体会通过 `install_python_packages` 提交包名和版本条件，执行记录会显示安装结果。同一会话后续任务可直接导入已安装的包。容器重建后按需重新安装。

依赖容器默认从官方 PyPI 下载与沙箱兼容的 wheel，再交给任务容器离线安装。可在 `workspace_app/.env` 通过 `WORKSPACE_PIP_INDEX_URL` 指定下载容器可访问的软件包源，例如 `https://pypi.tuna.tsinghua.edu.cn/simple`。解析和下载共用临时 pip 缓存，默认合计限时 240 秒，可用 `WORKSPACE_PIP_DOWNLOAD_TIMEOUT_SECONDS` 调整。需要代理时可设置 `WORKSPACE_PIP_PROXY`，默认沿用 Docker 引擎配置的 HTTPS 代理。适合预先制作沙箱镜像的依赖包括需要源码编译、系统库或大型 GPU 运行时的包。

## Docker Compose

运行仓库根目录的 `docker compose up -d --build`。Compose 构建沙箱镜像并启动 `workspace-backend`，Vite 将 `/api/workspace` 代理到该服务。静态部署使用仓库的 `docker/nginx.conf`。服务默认复用 `agent_app/.env` 的 `MODEL_NAME`、`BASE_URL`、`API_KEY`，可复制 `.env.example` 为 `workspace_app/.env` 并设置 `WORKSPACE_MODEL_NAME`、`WORKSPACE_BASE_URL`、`WORKSPACE_API_KEY` 来选用其他支持工具调用的 OpenAI 兼容模型。

Compose 将宿主机的 `./workspace_app` 只读挂载到 `/app/workspace_app`。在部署目录编辑 Python 或 Markdown 文件会触发 Uvicorn 重载。更新挂载或服务环境变量后，用 `docker compose up -d --no-deps --no-build workspace-backend` 重新创建已有镜像的服务。改动 `workspace_app/requirements.txt` 时重建 `workspace-backend` 镜像，改动 `workspace_app/sandbox_runtime.py` 时重建 `workspace-sandbox` 镜像。空间数据由独立的数据卷保存，正在执行的任务会随进程重载而结束。

独立的 Workspace 服务调用平台 `/api/auth/me` 验证登录。文字对话可以直接回复。首次访问任务文件、执行命令或安装依赖时才创建 Linux 容器，同一个空间 ID 的后续执行任务串行复用它。每轮首次使用容器时，从已保存的快照同步工作区文件。任务结束时清理执行进程。根文件系统只读，任务进程以非 root 用户运行。每个任务容器的进程和线程共用 1024 个名额。镜像预装 Python、pandas、NumPy、SciPy、scikit-learn、Matplotlib、openpyxl 和 PyArrow，并配置了 Matplotlib 中文字体。

Compose 默认让执行容器加入项目的 `<项目名>_workspace_skills` 专用桥接网络，Workspace 后端也接入此网络。本机独立启动时默认使用 Docker `bridge`。访问公网和内网的能力取决于 Docker 宿主机的路由及防火墙。可在 `workspace_app/.env` 中用 `WORKSPACE_SANDBOX_NETWORK` 选择 Docker 网络，设为 `none` 时禁用执行容器联网。切换网络后重新创建 `workspace-backend` 服务容器，新建的会话容器会采用该设置。

受信任的内置技能可在包内用 `http_operations.json` 声明 HTTP JSON 操作的路径、方法、服务地址及超时。技能脚本通过随沙箱装配的 `script_http_client.py` 发起请求、按编号轮询。Workspace 校验本轮令牌和已加载的操作，只在操作配置启用 `forward_user` 时将当前账号认证传给服务。请求编号和令牌都在任务结束时失效。

Compose 默认让沙箱通过专用网络直连 `http://workspace-backend:8020/api/workspace/skill-http`。指定其他沙箱网络时，默认通过宿主机发布的前端端口访问连接入口。需要覆盖 Compose 的入口时，在项目根目录的 `.env` 设置 `WORKSPACE_SKILL_HTTP_URL`。本机独立启动时，沙箱默认访问 `http://host.docker.internal:8020/api/workspace/skill-http`。两个 BI 技能在包内声明复用现有 BI 接口，本机默认地址为 `http://127.0.0.1:8010`，Compose 默认通过 `http://bi-backend:8010` 访问，可设置 `WORKSPACE_BI_SERVICE_URL`。

容器默认在空闲 30 分钟后回收，可通过 `WORKSPACE_SANDBOX_IDLE_SECONDS` 调整。任务被停止、超时或容器异常时会回收对应环境。服务退出时也会清理容器。下一个任务会从保存的工作区文件恢复，并按需安装依赖。

空间、会话、任务记录和文件保存在 `workspace_data` 卷的 SQLite 数据库。页面显示最近 30 轮任务。每个空间最多 256 个文件，沙箱的 `/workspace` 使用随容器回收的 Docker 卷。单条命令限时 60 秒。单次任务默认限时 60 分钟，可在 `workspace_app/.env` 中通过 `WORKSPACE_RUN_TIMEOUT_SECONDS` 设置秒数并重启 Workspace 服务。等待用户回答的时间不计入任务时限。工具轮次用完后，智能体通过一次独立的纯文本请求总结已执行的结果。若最终答复异常且任务已有新产物，页面显示「部分完成」，并保存工作区文件和执行记录。停止或失败会保留上次提交的文件和本次可见的执行记录。服务通过单个 Uvicorn worker 管理后台任务。

## 本机开发

使用 Python 3.11 或更新版本，从仓库根目录运行以下命令。Docker Desktop 应切换到 Linux 容器。

```powershell
python -m pip install -r workspace_app/requirements.txt
docker build --target workspace-sandbox -t its-workspace-sandbox:local .
python -m uvicorn workspace_app.api:app --host 127.0.0.1 --port 8020
```

本机需要同时运行平台账户服务，默认地址为 `http://127.0.0.1:8000`。工作空间数据默认写入 `workspace_app/.data/workspace.sqlite3`。Vite 的 `VITE_WORKSPACE_PROXY_TARGET` 默认指向 `http://127.0.0.1:8020`。像其他工作区一样，通过同源代理访问 Workspace API。

Windows 本机开发会优先使用已安装的 Chrome。也可以执行 `python -m playwright install chromium` 安装浏览器，或通过 `WORKSPACE_CHROMIUM_EXECUTABLE` 指定路径。本机开发使用各会话的临时资料目录。Linux 的文件权限隔离可在 Compose 环境中验证。

Windows 开发服务使用单进程启动，修改 Python 源码或模板后需要重启 Workspace 服务。如果专家页面显示 `Not Found`，可打开 `http://127.0.0.1:8020/docs` 检查当前服务是否包含 `/api/workspace/experts`。

安装 `pytest` 后，运行 `python -m pytest workspace_app -q` 验证归属、上传和下载。设置 `WORKSPACE_TEST_DOCKER_IMAGE=its-workspace-sandbox:local` 可同时验证依赖离线安装、Deep Agents 写文件、执行脚本、持久化和停止流程。测试使用模拟模型和账户服务。

Deep Agents 的文件操作和 `execute` 通过项目的 `DockerSandbox` 对接。 [LangChain Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) · [Sandbox 与文件后端](https://docs.langchain.com/oss/python/deepagents/sandboxes)
