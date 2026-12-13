# AGENTS.md

Flet 桌面应用，通过 LangChain / LangGraph 与 LLM 对话，纯 Python。DeepAgents 已加入依赖但**尚未接入**（`src/cores/lc_agents.py` 中 `create_deep_agent` / `FilesystemBackend` 仅 import）。

## 当前状态（2026-10）

| 模块 | 状态 |
|---|---|
| chat 对话 | 可用：多轮对话、流式思考/工具调用/正文、中止、重试、删除、标题总结、截图粘贴、checkpointer 持久化 |
| settings | 可用：语言、默认模型、模型服务（provider / model 增删改拖拽） |
| docs | **占位**：导航到 docs 只清空会话 ID，主视图为空白 |
| agent（deep agent） | **占位**：`agent_main` / `agent_translation` / `state_graph_agent_update` 均未实现 |
| 复制 / 标题刷新 | 复制可用；标题刷新**占位**（`build_blk_title_rename` 无 `on_click`） |
| 添加附件 | 可用：选择本地图片 → 转存 PNG → 附件栏（与截图共用同一条链路） |

## Run

```shell
flet run -r src/main.py      # dev, 热重载（从仓库根目录运行）
flet run src/main.py         # 演示
```

- 入口 `src/main.py` → `ft.run(main)`；所有模块用**裸模块绝对导入** `from xxx import ...`（`endpoints` / `views.x` / `utils.x` 等）。原因：`flet build` 打包时 `src/` 就是应用根，bundle 里 `main.py` 与 `views/ components/ cores/ utils/ locales/` 同级，**不存在 `src` 包**。
- `pyproject.toml` 是依赖与 Flet 配置的唯一来源：`[tool.flet.app] path = "src"` 指定应用目录（bundle 根 = `src/` 内容），dev 状态目录 `.flet/` 也生成在 `src/` 下。
- 测试：`.venv\Scripts\python.exe -m pytest tests/ -v`（仓库自带 `.venv`）或 `python -m pytest tests/ -v`；`[tool.pytest.ini_options].pythonpath = ["src"]`（裸导入要求 `src/` 在 `sys.path`），`asyncio_mode = "auto"`。当前 65 项全部通过。
- **`tests/` 被 `.gitignore` 忽略**（与 `storage/` 一样），不受版本控制。
- **LangChain OpenAI 的 `reasoning_content` 支持已内置于仓库**（`src/cores/lc_hotfix_openai.py`），无需再改 site-packages；README 里的手工 patch 是等价说明（README 的运行路径仍写作 `main.py`，已过时）。

## 设计基调

- **目标用户：自己 + 懂 LLM 的人**，不是纯小白。一切设计以此为出发点。
- **宁简勿繁：** 每加一层 UI（弹框、确认步骤、向导），先问"对我自己真的必要吗？"
- **直接操作 > 模态阻断：** 能用内联编辑就内联，能用拖拽排序就拖拽，弹框是最后的选择。
- **这是个人学习项目：** 探索和讨论本身就是目的，架构决策可以改、可以重构。

## 核心架构：EndPoints 通信枢纽

**禁止 import 环，禁止直接 import 有状态实例。** 跨组件通信（读别人的 ref / View / 运行时数据）通过 `src/endpoints.py` 的 `EndPoints` 类查表完成。

| 对象 | 做法 | 示例 |
|---|---|---|
| **无状态行为**（`@classmethod` / 纯函数） | **直接 import**（Python import 本身即查表） | `MessageBlockCommon.build_blk_user_msg`、`AlertCommon.alert_model_config_error` |
| **有状态实例 / `ft.Ref` / View** | 走 `EndPoints` | `EndPoints.chat["chat_body"]`、`EndPoints.views["settings_view"]` |
| **可变全局数据** | 走 `EndPoints.runtime` | `EndPoints.runtime["app_util_lang"]` |

**无环是硬约束**（import 环是唯一硬伤）：被多处 import 的无状态模块，自己**不得反向 import** 任何 `src/components/*` 或 `src/views/*`；需要反向触发就改走 `EndPoints` ref。

端点分组（只列当前实际存在的键）：

| 分组 | 键 | 说明 |
|---|---|---|
| `root` | `page` / `navigation` / `main_view` | `page` 是 `ft.Page` 本身，其余为 `ft.Ref` |
| `root` | `add_model_dialog` / `edit_model_dialog` | 两个模型弹框的 ref |
| `input` | `input_panel` / `input_attachments` / `input_textfield` / `input_model_select` / `input_model_reason` / `input_send_btn` | 输入面板全局 ref，chat / agent 共用，依赖 session 互斥 + 每次重建 |
| `chat` | `lv1_view` / `lv2_view` / `chat_view` / `chat_list` / `chat_header` / `chat_body` | 对话视图与子块 |
| `settings` | `lv1_view` / `lv2_view` / `lv3_view` / `settings_view` | 设置视图布局 |
| `settings` | `switch_language` / `default_chat_model` / `default_agent_model` / `default_summary_model` / `default_translation_model` | 设置页显示值的控件 ref |
| `settings` | `providers_list` / `provider_models` / `provider_api_type` / `provider_del_btn` | 模型服务页内部控件 |
| `views` | `main_view` / `chat_view` / `navigation_view` / `settings_view` | **View 实例**，可调 `.render_full()` |
| `runtime` | `app_path_root` / `app_path_data` / `app_path_temp` / `app_util_conf` / `app_util_cache` / `app_util_profile` / `app_util_filedata` / `app_util_lang` | 初始化于 `main.main()`。`app_path_root` = `main.py` 所在目录（dev 为 `src/`，打包后为 bundle 根），**只用于只读资源**（`locales/`）；可写文件一律走 `app_path_data` / `app_path_temp`（= `FLET_APP_STORAGE_DATA` / `FLET_APP_STORAGE_TEMP`，环境变量缺失时回退 `<repo>/storage/data|temp`，覆盖直接 `python src/main.py` 的场景） |
| `runtime` | `app_language` / `llm_protocol` / `last_provider_name` / `lc_agents` | 运行期可变状态 |
| `runtime` | `session_id_chat_current` / `session_id_chat_last` / `session_id_agent_current` / `session_id_agent_last` | 会话互斥标记 |
| `tmp_msgs` | 普通 dict（不是 `ft.Ref`） | key 为 `session_id`，见下方结构 |

- `EndPoints.views["settings_view"]` 是 **View 实例**；`EndPoints.settings["settings_view"]` 是该 View 内 `ft.Ref[ft.Row]`（控件本体），二者不同。
- `runtime` 里的 `session_id_chat_current` / `session_id_agent_current`：chat 与 agent **至多一个非 None**；`*_last` 用于判断重复点击与切回时渲染哪条会话。
- ⚠️ **不要在 `__init__` 阶段访问 `EndPoints.root["page"]`**：导入顺序导致此时为 `None`；同理 `app_util_lang` 等 runtime 工具在 `main()` 中才就绪。
- 所有 `ft.Ref` 取值需加 `.current`。
- `EndPoints.tmp_msgs[session_id]` 字段：`status`（`start` / `reasoning` / `tool_call` / `text` / `stop` / `error` / `aborted`）、`aimsgs`（流式块列表）、`reason`（错误首行）、`detail`（完整错误文本）、`click_count` / `rendered_click_count`（面板同步判定）。

### `src/components/common.py` — 无状态 UI 积木层

跨组件复用的**无状态积木**集中放这里，任何组件可直接 import。现有分组：

| 类 | 职责 | 当前成员 |
|---|---|---|
| `AlertCommon` | 弹窗提示 | `alert_model_config_error` / `alert_model_config_none` |
| `MessageUtilsCommon` | LangChain 消息对象 → 渲染数据（不造 ft 控件） | `format_ai_msg_content` / `format_tool_msg_markdown` / `format_user_msg_markdown` / `session_id_current` |
| `MessageBlockCommon` | 纯消息块渲染（回调由调用方注入） | `build_blk_user_msg` / `build_blk_ai_reasoning` / `build_blk_ai_tool_call` / `build_blk_ai_text` / `build_blk_ai_text_finally` / `build_blk_ai_summary` / `build_blk_err_msg` / `callback_reasoning_subtitle_switch` |
| `InputCommon` | 输入面板 + 附件栏 | `build_blk_input_panel(tools)` / `build_blk_input_textfield` / `build_blk_input_attachments` / `build_blk_input_attachment` / `refresh_input_attachments` / `callback_attachment_del` |

准入标准（**二者缺一不可**）：

| # | 条件 | 说明 |
|---|---|---|
| 1 | **无状态** | 不持有实例状态 / `ft.Ref`；不读写 `EndPoints.chat` / `EndPoints.settings` |
| 2 | **可复用** | 同一块 UI 已在多处出现，或已预见会被多处调用 |

- 层级：`common.py` → `<Subject>Common` 类 → 方法名与组件层保持同一套约定（`build_blk_*` / `callback_*`）；`MessageUtilsCommon` 只做数据归一化，不带 `build_blk_`。
- `MessageUtilsCommon.format_user_msg_markdown(text)`：用户纯文本 → Markdown。给每个非空行尾补两个空格（CommonMark 硬换行），`\r\n` / `\r` 先归一化，围栏代码块（三反引号 / 三波浪线）内部不处理。`build_blk_user_msg` 在交给 `ft.Markdown` 前必须经过它，否则单个 `\n` 会被折叠成空格。
- `InputCommon` 只接收调用方组装好的 `tools` 控件；工具菜单、切模型/思考/搜索、发送仍留在 `ChatInput`（差异面）。
- `MessageBlockCommon` 中带动作的块用**参数注入**回调（如 `on_retry=None`），不传就不渲染对应按钮，避免反向 import 组件。
- 触发层级在 `page` 上的弹窗（`show_dialog` / `pop_dialog`）天然满足准入。
- ⛔ **不合准入的典型**：带 `ref`、携带表单控件对象做 `data` 传递、保存后要回写状态、跨组件读写 `EndPoints.tmp_msgs` 状态机 → 留在原组件或走 `EndPoints`。

## ⚠️ `ft.Ref` 弱引用与 GC 陷阱

`ft.Ref` 内部对控件的引用是**弱引用**。当 ref 对应的控件被从 widget 树移除，且没有其他 Python 变量强引用该控件时，Python GC 会回收它，导致 `ref.current` 变为 `None`。

**基础规避：** 把控件实例保存在 View 的 `self` 属性中（View 实例经 `EndPoints.views[...]` 常驻），构建一次、复用，不要每次渲染重建。

```python
class SettingsView:
    def __init__(self):
        self.blk_switch_language = SettingsGeneral.build_blk_language_switch()

    def render_lv2(self, e=None):
        self.lv2_view.content = ft.Column(controls=[self.blk_switch_language, ...])
```

**另一个前提：`ft.Ref` 在控件构造期绑定，不是挂载期。** `BaseControl.__post_init__` 执行 `ref.current = self`；两个 View 若都在 `__init__` 构造带同一 ref 的控件，后构造者会永久覆盖前者。因此：

- `ChatView.render_lv2` **每次渲染重建输入面板**（构造即绑定 → 当前挂载的那份持有 ref）
- 将来的 `AgentView` 也必须每次导航重建，不能在 `__init__` 常驻

### 进阶陷阱：`Prop` 相等跳过让「重建 + 挂 content」也失效

即使把控件挂进 `self.xxx.content`，只要容器**每次渲染重建子树**，这次赋值仍可能被**静默丢弃**：

- `Container.content` 等字段是 Flet 的 `Prop` 描述符（`flet/controls/value_types.py::Prop.__set__`）。赋值时若新旧值 **dataclass 值相等**会直接 `return`，什么也不存。
- 同工厂、同参数、同状态重建的两棵子树必然值相等：`ref` 是 `InitVar`（`base_control.py:232`）、`_i` 是 `compare=False`（`base_control.py:212`），**都不参与 `__eq__`**。
- 所谓「同状态」很容易被运行期数据决定：输入框为空且无附件时，两次构建的输入面板才相等；**留了草稿或附件反而不相等**，于是这个 bug 表现得「时好时坏、概率不高」。

**后果分两种，取决于新子树是否被 `self.xxx` 锚定**（本项目 `render_lv2` 里 `self.input_panel = ...` 正是锚定）：

| | 子树被 `self` 锚定 | 子树未被锚定 |
|---|---|---|
| 丢弃的是 | 只是外层容器 | 外层容器 + 无其他强引用的子控件 |
| `ref.current` | **有效，但指向未显示的新控件** | 变回 `None` |
| 症状 | **静默错数据**（不报错，只是写不进去 / 显示不同步） | 延迟抛 `AttributeError: 'NoneType' object has no attribute ...` |
| 触发时机 | 下一次事件回调 | 下一次碰 `ref.current` 的回调 |

静默错数据的机理：客户端只按 **control id** 上报改值（`UPDATE_CONTROL_PROPS`），服务端 `session.apply_patch` 只在 `__index` 里按 id 查控件（`flet/messaging/session.py:303`）——**只有真正下发过的那份才收得到用户输入**。于是：

- 用户敲进**界面那份**（旧控件）
- 服务端读 `ref.current`（新控件）→ 恒为空
- 回写 `ref.current.value = ""` 也落在新控件上 → **界面上的字清不掉**

**共同判据：`ref` 指向的控件 ≠ 界面上显示的控件。** 这是这类 bug 的唯一特征，比记“哪个被 GC 了”实用得多。

**规避：先清后赋（clear-then-set）**

```python
# 先置 None 把已存储的旧值弹出，下一次赋值才会真正存储新子树 → 新控件获得强引用
# 这是针对 Flet 内部"相等跳过"的 workaround，必须配注释说明意图
self.chat_input.content = None
self.chat_input.content = ft.Column(controls=[...])
```

diff 层按**对象身份**（`src is not dst`）判定单子字段变更，所以 UI 会真正切到新子树，ref / UI / 强引用三者一致。

#### 自检清单：以下特征同时成立 → 必踩，写代码时就该先清后赋

| # | 特征 |
|---|---|
| 1 | 容器**每次渲染重建**子树（`content = ft.Column([...])`） |
| 2 | 子树内带 `ref`，且是 `EndPoints` 里的**全局 ref** |
| 3 | 存在**值相等**赋值的可能（同工厂、同参数、同状态重建） |
| 4 | 失败**延迟暴露**（要等某次事件回调才炸或才出错数据，如 `on_hover` / `on_click`） |
| 5 | **容器内容整体替换**（`self.xxx.content = Column([...])`）——即使子树里没有 ref 也会踩：`chat_body.content` 被跳过后，后续 `content.controls.clear() / append()` 全作用在界面不显示的 Column 上 |

隐蔽性来自「病因在赋值行静默跳过，报错（或错数据）出现在几百毫秒后的另一个回调里」，中间还隔着一次切页。

#### ⛔ 反直觉：这类问题**不要**用「锚定子树保活」修

把实例存到 View 的 `self` 会**更糟**：保活让 `ref` 指向**未被存储、界面也不显示**的新控件，而事件（hover/click）来自界面上那个旧控件 → 静默错数据。
**只有先清后赋能保证 ref / 界面 / 强引用三者落在同一棵新子树上。**

已确认案例：

| 位置 | 失效对象 | 表现 |
|---|---|---|
| `chat_input`（切走再切回且状态未变） | 面板 + 内部 `input_textfield` ref | 输入框有字但发送提示 `input content is empty`，且字清不掉 |
| `chat_view.render_lv2` 的 `lv2_view.content` | 输入面板整体 | 同上（ref 绑新面板、界面挂旧面板） |
| `chat_view.render_lv2` 的 `chat_body.content` | 消息 Column | 切会话后 `controls.clear()` 清的是未显示的 Column，旧消息残留 |

## i18n 自动刷新（语言切换）

回调 `callback_language_switch` 在 `src/components/settings_general.py`。

1. 显示 i18n 文本的控件携带 `data={"i18n_key": "key_name"}` 自标识
2. 切换时遍历导航栏 → 设置 Lv1 → 设置 Lv2，通过 `data["i18n_key"]` 匹配并更新 `.tooltip` / `.content` / `.value`
3. 同步模式 Flet 自动 flush；异步需手动 `page.update()`

- 遍历实现为 `SettingsGeneral.refresh_i18n(control)`：**递归**走 `content` / `controls` / `items` / `title` / `subtitle` / `leading` / `trailing`，命中带 `i18n_key` 的控件后按类型回写（`ft.Text.value` / `ft.Button.content`（仅文本时）/ `ft.IconButton.tooltip`）。因此 Lv2 的嵌套层级变化不影响刷新，新控件只要挂上 `i18n_key` 即可自动生效。
- 遍历范围仍只到 Lv2 为止：Lv3（模型服务详情）与其他组件（chat 头 / 输入面板）**不会自动刷新**；要么重新渲染，要么重启。
- 设置 Lv2 的“默认模型”板块目前未挂 `i18n_key`，切换语言不会刷新，需要补 `data={"i18n_key": ...}`。
- 整个过程包在 `try/except` 中只打 `logger.warning`，新增控件漏挂 `i18n_key` 不会报错，只会保持旧语言。
- 翻译 key 为**扁平 key-value**，文件在 `src/locales/{lang}.yaml`（`en`、`zh_cn`；运行时按 `app_path_root/locales/` 定位，随 bundle 打包）；`LanguageUtils.translate` 缺失时返回 `??key??`；语言文件**加载失败**时（`app_language_dict is None`）同样返回 `??key??`，不再抛 `AttributeError`。

## 对话数据流（chat）

### 持久化与读历史

- **checkpointer**：`LCAgents.__init__` 创建 `AsyncSqliteSaver`，db 文件为 `app_path_data/checkpointer.db`；连接是惰性的，删除前必须 `await setup()`。
- **读历史**：用「空壳只读图」`LCAgents.state_graph_chat`（`MessagesState` + 一个 `noop` 节点）`await graph.aget_state(cfg)`，消息在 `.values["messages"]`。状态 schema 必须与写入方一致（`create_agent` → `MessagesState`；`create_deep_agent` → `DeepAgentState`）。`state_graph_agent_update` 目前是空实现。
- **会话元数据**：顺序与标题存 `app_path_data/sort_chat.yaml`（经 `FileDataUtils`，`data_type="sort_chat"`）。
- **状态镜像**：`app_path_data/tmp_msgs_state.yaml` 存 `status` / `reason` / `detail`，启动时由 `CacheUtils.tmp_msgs_state_sync` 镜像进 `EndPoints.tmp_msgs`。

### 发送与流式消费（`ChatBody.msg_update_stream`）

1. 封装 `HumanMessage`（uuid 作 id），调用 `astream_events({"messages": [human_msg]}, version="v3", config={"configurable": {"thread_id": session_id}})`。
2. `tmp_msgs_init(session_id, status="start")` 整体替换 dict，并保存 `round_msgs` 对象身份用于收尾核对。
3. 两条独立投影并发消费（共享同一个 pump）：
   - `astream.messages` → 每条 message 内再 `asyncio.gather(consume_reasoning, consume_tool_calls_args, consume_text)`
   - `astream.tool_calls` → `consume_tool_calls_output`（回填工具结果，**只允许订阅一次**）
   - `consume_tool_calls_args` 结束前调 `_consume_tool_calls_finally`：拿 `.tool_calls` 的**最终列表**补齐「delta 投影里没有」的工具块（上游把 id/name 只放在 `content-block-start` 上、整条消息回放等情况下会整段丢失），保证界面首屏与库一致；正常流里是空转
4. 每个消费者都：检查 `status in ("error", "aborted")` → `await astream.abort()`；维护 `is_current` / `is_synced`；只有两者同时成立才碰界面。
5. `status` 状态机：`start` → `reasoning` / `tool_call` / `text` → `stop`（正常）或 `error` / `aborted`（异常 / 用户停止）。
6. `msg_aborted_post_processing` **首个错误优先**：`status` 已是 `error` / `aborted` 时只 `abort()` 返回，避免多个消费者各渲染一个错误块。

### 收尾（`msg_update_stream` 尾部）

- **身份核对**：`EndPoints.tmp_msgs.get(session_id) is not round_msgs` → 本轮已被新轮次顶掉，整体放弃收尾（不写 stop、不切面板、不重复渲染）。
- **error / aborted**：
  - `msg_aborted_save` 把 `aimsgs` 重建为一条 `AIMessage` 写回 checkpointer：复用本轮已落库 AIMessage 的 `id`（否则会追加而不是替换）、`RemoveMessage` 删除多余半成品、`tool_calls=[]`、`as_node="model"`、`response_metadata={"finish_reason": "stop", "output_version": "v1"}`。
  - 持久化 `tmp_msgs_state.yaml`。
  - `error` 的块在这里渲染；`aborted` 已在 `ChatInput` 停止回调里即时渲染（避免工具静默期干等）。
- **正常结束**：
  - `status="stop"`，删除状态镜像。
  - `len(aimsgs) > 2`：把中间块搬进 `build_blk_ai_summary()`（AI Summary），最后一块替换为 `build_blk_ai_text_finally`；否则只替换最后一块。
  - 滚动到底 + `page.update()`，发送按钮图标恢复 `SEND`。
  - 若列表标题仍是 `new_session`，`run_task(callback_msg_title_summary)` 生成标题。

### 重试（`ChatBody.callback_msg_retry`）

- 只允许在一轮已结束时触发（`status in stop/error/aborted`），否则忽略；开头立刻把 `status` 置为 `start` 抢占，防止双击发出两个流。
- 界面：倒序找最近的 `user_msg` 块，用**正索引** `controls[:len(controls) - idx + 1]` 保留它，退掉其后的块（不要写 `-idx + 1`：`idx=1` 时会退化成 `[:0]` 清空面板）。
- 删库：读 `state_graph_chat` 快照，用 `{"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *keep]}` + `as_node="model"` 把最近一轮删掉；**删库必须早于重发**。
- 删库失败：`status` 还原为 `error`，追加错误块并 `return`（此时 `user_msg` 块仍在，重试按钮仍可用）。
- 成功后 `await msg_update_stream(user_msg=...)`。

### 消息删除（`ChatBody.callback_msg_delete`）

删除按钮挂在 `build_blk_user_msg` / `build_blk_ai_text_finally` 的删除图标上，`data={"blk_type": ..., "blk_obj": <块自身>}`，`async`（要 `await aupdate_state`）。

- **守卫**：`status not in (None, "stop", "error", "aborted")` → 流式中忽略（`consume_*` 按 `controls[-1]` 原地追加，中途截断会让后续 delta 写错块）。
- **两种语义**：`user_msg` 连自己一起删；`ai_msg` 删掉本轮全部 AI 输出、保留本轮开头那块 user_msg。
- **定位（`offset`）**：倒序数到被点块得 1-based `offset`；`user_msg` → `cut_idx = len - offset`，`ai_msg` → 跳过 `idx <= offset` 往前找 user 块 → `cut_idx = len - idx + 1`。锚点不在树上（`offset == 0`）直接放弃，不猜。
- **`offset` 只用于跳过，不参与减法**：写成 `len - idx - offset + 1` 时 `offset=1` 退化成 `len - idx`，正好把 user_msg 也删掉（只有 user + AI 两块时 = `[:0]` 清空面板）。
- **顺序与重试相反：先删库，再删界面**。删除不可逆 —— 库失败时界面保持原样（两者仍一致），能直接重试；先删界面则库失败后两者分叉，切走再切回内容“长回来”且无任何提示。
- **DB 保留边界**：`n_keep` = 界面保留的 user 块数，`last_is_user` = 保留段末块是否是 user 块。只看 `n_keep` 会误判 —— 「保留 U2 但删掉第 2 轮 AI」与「整轮保留」的 `n_keep` 都是 2。`last_is_user` 取 `human_idx[n_keep-1] + 1`（该轮只留 HumanMessage），否则取 `human_idx[n_keep]`。不用 `data["user_msg_id"]`：发送 / 读库两条路径都没传值，恒为 `None`。
- **删完必须重置缓存**：`keep` 恒为 `messages` 前缀 → 尾部必被截断 → `tmp_msgs_init(status="stop")` + `tmp_msgs_state_del`。
- **删库失败**：界面不动，末尾补 err 块（i18n `delete_failed` / `delete_failed_desc`）。
- `await` 之后面板可能被重建：重新取 `chat_body` 并核对 `len(controls)`，不一致则跳过界面截断（库已是正确状态，重进会话会按库重渲染）。

### 会话列表与切换

- **新建 / 删除 / 拖拽排序**：`ChatList.callback_session_add` / `callback_session_del` / `callback_sessions_reorder`，UI 与 `sort_chat.yaml` 同步。
- **删除**：`tmp_msgs_del`（只在 `status` 为 `None/stop/error` 时真删）+ `tmp_msgs_state_del` + `LCAgents.session_delete`（`setup()` → `adelete_thread`）。
- **切换 / 重复点击**：`callback_session_msgs_render` 用 `session_id_chat_last` + `session_id_chat_current` 判定重复点击；切换时清空 `chat_body`、更新互斥标记、`click_count += 1`（首次则 `tmp_msgs_init`）、渲染 header、刷新附件、`run_task(session_msgs_render)`。
- **渲染历史**：`session_msgs_render` 用 `HumanMessage` 把消息切成「用户块 + 消息段」；`_session_msgs_merge` 判定是否折叠进 AI Summary（AI 消息 ≥2、末条是 AIMessage、末块是 text 才折叠）；`_session_msgs_group_render` 先渲染 AIMessage，再按 `tool_call_id` 把 ToolMessage 回填到工具块（用 id 而不是位置，容忍中止补写后的乱序）。
- **流式补录**：若当前会话 `status` 非终态，`ChatBody.msg_update_rebuild(aimsgs)` 补上未落库的块，并把 `rendered_click_count` 同步为 `click_count`。若 `status` 是 `error/aborted`，再补一个错误块。

### 其他约定

- **会话 ID 互斥**：`session_id_chat_current` 与 `session_id_agent_current` 至多一个非 None；停在 docs/settings 时都为 None。ID 格式为 `<user>_chat_<uuid>` / `<user>_agent_<uuid>`，附件按 `startswith(session_prefix)` 天然隔离。
- **重试 / 删除 / 中止保存留在 `ChatBody`**：它们读写 `tmp_msgs` 状态机并跨组件改面板，不满足 common 准入；agent 侧将来各写一套，但 `as_node` 显式、`tool_calls=[]` 等机制注释只保留一份。
- **刻意复制的注释/代码不合并去重**：灰底机制注释共 4 份拷贝（`chat_header` ×2 / `settings_model_services` ×2，grep `灰底机制 ⚑` 可全数列出）；`format_markdown_style_tool_call` / `format_markdown_style_reasoning` 两份样式表同理。目的都是任意阅读入口就地自解释（Flutter 侧实测型知识，隔层引用容易被绕过）；修改时 grep 标记 / 对照孪生方法**全文同步**。此条优先于上一条——后者适用于能被单处注释覆盖的代码级机制。

## 视图层级

- **MainView** — 只有一个 `ft.Container`（`EndPoints.root["main_view"]`），导航切换时替换其 `content`。
- **NavigationView** — 左侧 40px IconButton 导航栏（chat / docs / settings），`data={"selected_tag": ...}` 切换，`last_selected_button` 去重。
  - `chat`：注入 `chat_view` → `render_full()` → 若列表为空先新建会话 → 按 `session_id_chat_last` 恢复上次会话（没有则渲染第一项）。
  - `docs`：**只清空 chat / agent 的 `*_current`**，主视图保持空白（占位）。
  - `settings`：清空会话 ID → 注入 `settings_view` → `render_full()`。
- **SettingsView** — 三级布局：Lv1（Button 分类菜单）→ Lv2（板块内容）→ Lv3（模型服务详情，追加到 `settings_view.controls` 尾部）。
  - `render_lv2` 用 `last_selected_tag` 去重。
  - `render_lv2_content` 开头把 `settings_view.controls` 截回前 3 项，以清掉 Lv3。
  - `callback_provider_details_render` 把 `blk_models` 存到 `EndPoints.views["settings_view"].blk_models`，防止 GC。
- **ChatView** — Lv1（会话列表）+ 可拖拽分割线 + Lv2（`chat_header` / `chat_body` / 输入面板）。
  - 分割线：`GestureDetector` 7px 热区，`lv1_width` 限制在 200–300，`on_pan_end` 写入 `profile.yaml`。
  - `chat_body` 的 `ft.Column` 用 `scroll=AUTO` + `horizontal_alignment=STRETCH`；横向铺满由 STRETCH 负责（`expand` 在滚动列里无效）。
  - 输入面板在 `render_lv2` **每次重建**（`InputCommon.build_blk_input_panel(tools=ChatInput.build_blk_input_tools())`），并对 **`lv2_view.content` / `chat_body.content`** 一律**先清后赋**（两处都不能省，理由见上方自检清单第 1/3/5 条）。
  - **标题控件跨组件定位走 `chat_header.data`**：`ChatHeader.build_blk_header` 挂载 header 后把 `{"title_textfield": ..., "measure_text": ...}` 写进 header 容器的 `data`（`data` 是 `skip_field`，不参与序列化）。`common.py` 的自动总结与 `chat_list.py` 的删除清空都从这里取引用，**禁止 `chat_header.content.controls[i]` 索引**——header Row 里测量块占 `controls[0]`、标题块是 `controls[1]`，索引一旦错位赋值会静默落在错误控件上（不报错、界面不变），曾导致首次回答后右侧顶部标题不刷新。

## 组件设计约定

- 工厂方法用 `build_blk_***` 前缀，`@classmethod`；调用一次后存进 View 实例变量，**不要反复调用**
- ⚠️ 若工厂返回的子树内含 `ref` 且被挂到**每次重建**的容器上，赋值时务必**先清后赋**（见上方自检清单）
- ⚠️ 判据不是「我有没有强引用它」，而是「**这份控件这次真的下发给客户端了吗**」；`ref.current` 不为 `None` 也可能是错的（指向未显示的那份）
- `build_blk_*` 用于**可复用**的块；**单次使用且由回调触发**的渲染允许内联构建（命名 `callback_*_render`）
- 跨组件通信走 `EndPoints`（有状态）；**无状态积木可直接 import**
- 当前组件工厂：`chat_list` / `chat_header` / `chat_body` / `chat_input`（对话）、`settings_general`（国际化）、`settings_model_services`（模型服务）、`settings_default_models`（默认模型）、`common`（`AlertCommon` / `MessageUtilsCommon` / `MessageBlockCommon` / `InputCommon`）
- 输入面板分层：`InputCommon` 负责面板/附件等通用积木，`ChatInput` 只保留差异面（`agent_type = "chat"`、工具菜单、发送/切模型/切思考/切搜索）。
- `ChatBody` 内部按职责分三类方法：`msg_*`（流程 / 持久化）、`consume_*`（流式消费）、`callback_*`（UI 回调）；`chat_list` 的内部辅助函数用 `_session_msgs_*` 下划线前缀。
- 可能耗时或需要 `await` 的回调（切换模型 / 思考）写成 `async def`；阻塞型重活放到 `asyncio.to_thread`，**worker 线程内禁止触碰 ft 控件**。
- `await` 之后 `e.control` / `e.page` 可能已失效（切页会重建子树）：先取出 `page = e.page`，之后重新从 `EndPoints` 取 ref 并判空。

### 命名约定：Subject-First 分组

**宁牺牲单函数可读性，也要大纲层次清晰。** 同一模块下函数多了以后，`subject` 放最前能让相关函数自然聚簇。

| 类别 | 结构 | 示例 |
|---|---|---|
| 工厂方法 | `build_blk_<subject>[_<sub_subject>][_<action>][_<type>]` | `build_blk_provider_item`、`build_blk_providers_list`、`build_blk_provider_add_btn` |
| 回调方法 | `callback_<subject>[_<sub_subject>]_<action>` | `callback_provider_details_save`、`callback_sessions_reorder` |
| common 积木 | 与所属类一致：`<subject>_<action>`（`AlertCommon`）或 `build_blk_*` / `callback_*`（`MessageBlockCommon` / `InputCommon`） | `alert_model_config_error`、`build_blk_err_msg` |
| 解析层（`HTML_Utils`） | `<subject>_<action>_<engine>` / 常量 `<SUBJECT>_<ENGINE>` | `antibot_check_ddg`、`unwrap_redirect_bing`、`ANTIBOT_MARKERS_DDG`（详见下文「搜索引擎的分层归类」） |

- `<type>` 后缀：`_btn`(Button) / `_tile`/`_item`(ListTile/列表项) / `_list`(ReorderableListView 等)
- 单数主体 = 操作单实体；复数主体 = 操作整个集合（`provider_item_add` vs `providers_reorder`）
- 特例：模块中只有一组回调且 `<subject>` 不明显时可省略（如 `callback_language_switch`）

## 智能体核心层（`src/cores/`）

- **`lc_agents.py` — `LCAgents`**（经 `EndPoints.runtime["lc_agents"]` 常驻）
  - 模型名格式为 `<provider>/<model_name>`（`ProfileUtils.default_model` 返回）；`agent_chat_update` 从 `ConfigUtils` 取 api_type / key / url 后装配。
  - 工具按 `web_search` 开关装配：始终有 `get_currently_datetime_and_weekday`；开启时再加 `http_request_get_with_keyword` / `http_request_get_with_url`。**`LC_Tools` 只暴露这三个 `@tool`**，任何引擎的取数细节都写在方法内部或 `HTML_Utils`，不往本类加辅助方法。
  - `OpenAI` 协议走 `HotfixChatOpenAI`（见下）；其余（如 `Ollama`）走 `init_chat_model`。
  - `create_agent(model=..., checkpointer=..., tools=...)` 构建 chat 智能体；`agent_main` / `agent_translation` / `state_graph_agent_update` 仍是占位（deep agent 待接入）。
  - `AsyncSqliteSaver` checkpointer 在 `__init__` 创建（惰性连接）。
  - `agent_chat_update` 是同步实现，失败返回错误字符串、成功返回 `None`；`agent_chat_update_async` 用 `asyncio.to_thread` 把重活挪出 event loop。**worker 线程内禁止触碰任何 `ft` 控件**；`agent_chat_loading` 期间调用方应忽略重复切换。
  - `extra_body_update_reasoning_level` 按 profile 的思考强度拼 `reasoning_effort`（`Auto` 时移除 `reasoning_effort` / `allowed_openai_params`；`Off` → `"none"`；`Low/Medium/High` 对应小写值）。
  - `agent_summary_update` 使用 `reasoning_effort="none"` + `allowed_openai_params` 的非思考配置。
  - `state_graph_chat_update` 构建 `MessagesState` + `noop` 节点的只读图；`state_graph_agent_update` 为空。
  - `session_delete` 先 `await setup()` 再 `adelete_thread`。
- **`lc_hotfix_openai.py` — `HotfixChatOpenAI(ChatOpenAI)`**
  - 只覆盖 `_convert_chunk_to_generation_chunk`，把流式 delta 的 `reasoning_content` 转成 `{"type": "reasoning", "reasoning": ..., "index": REASONING_BLOCK_INDEX}` 块；同 delta 有正文时再追加 `{"type": "text", ...}`。
  - 合并键 `REASONING_BLOCK_INDEX = "lc_reasoning_0"`：**不能用整数 `0`**（见下方「LangChain 注意事项」的撞桶说明）；`merge_lists` 只认 int 或 `lc_*` 字符串作合并键，故必须带 `lc_` 前缀。
  - 同一 delta 带 `tool_calls` 时不改写 content（否则 v3 管线走 Responses 分支，工具增量从事件流消失）。
  - 不要用 `init_chat_model` 注入子类：其私有表 + `lru_cache` 固定 `ChatOpenAI`。
- **`lc_tools.py` — `LC_Tools`**：LangChain `@tool` 工具（当前：时间日期、关键词搜索、URL 抓取转纯文本）。
  - 工具内**异常不外抛**（返回字符串让模型看到失败原因），HTTP 请求必须带 `timeout`（当前 20s）。
  - `http_request_get_with_keyword` 的流水线固定四段，顺序不可换：**查表拼 URL**（`HTML_Utils.WEB_SEARCH_ENTRY[engine]`，`{keyword}` 由 `quote` 填）→ **`requests.get`**（UA / `timeout` / 代理，配置读 `app_util_profile`）→ **反爬拦截**（按引擎分派）→ **`http_content_format_keyword_<engine>`** 解析成 Markdown 编号列表。工具只负责"取"，URL 处理与 DOM 抽取全在 `HTML_Utils`。
  - **DeepSeek 是唯一的非 GET 引擎**：它是 POST + Bearer 鉴权的 JSON API，与上面四段没有一步相同（关键词在请求体而非 URL、要带认证头、响应固定 JSON），∴ 在 `http_request_get_with_keyword` 内部**独立成一段并直接 return**，不另起方法。分派点必须在 `proxies` 之后（代理两条分支共用）、UA 之前（API 不需要浏览器 UA）。
  - **SearXNG（JSON API）**：入口地址来自设置页的 `web_search_api_url()`（`WEB_SEARCH_ENTRY["searxng"] = "{base_url}/search?q={keyword}&format=json"`，`{base_url}` 是唯一由配置提供的占位，其余模板没有它、`format` 的多余 kwarg 会被忽略）。工具内归一化顺序：`strip().rstrip("/")` → `"Disable"` 视为未配置 → 末尾 `/search` 剥掉（填基础地址或完整端点都能用，避免 `/search/search`）；归一化后为空则 `logger.warning` + 返回 `请求失败: 未配置 SearXNG API 地址 ...`，**不发请求**。响应体按 `res.content.decode("utf-8")` 取（JSON 固定 UTF-8，`res.text` 的 charset 探测会误判中文），解析器只渲染 `results` 的 `title`/`url`/`content`，条数上限来自设置页（见下「结果条数上限」），`unresponsive_engines` 只写日志。实例未在 `settings.yml` 的 `search.formats` 加 `json` 时返回 403 → 工具直接给出可操作提示（否则报错原文只有 `403 Client Error`）。
  - **SearXNG 不做反爬 / 跳转还原**：它自己返回 JSON，上游引擎被限流体现为 `unresponsive_engines` 字段（只写日志，不影响返回文本）；`results` 里的 `url` 已是绝对地址。
  - **DeepSeek（JSON API）**：`WEB_SEARCH_ENTRY["deepseek"]` 是**固定地址且没有占位**（关键词走请求体，`format()` 对无占位模板是空转，URL 不会被拼进 query）。请求体 `{query, count, need_content: false}`：`need_content=False` 是刻意的——接口会连带返回整页正文（单条动辄数万字符），对"先挑链接、再用 `http_request_get_with_url` 抓详情"的工具分工是纯浪费。摘要取 `summary`（600–800 字符，官方说明面向模型阅读），为空回退 `snippet`。`count` **直接取 `web_search_max_number()`，工具层不夹取也不兜底**（与三个 HTML 引擎的 `max_results` 同一口径：取值完全来自配置；设置页滑块 `min=1 / max=20` 天然落在接口允许的 1–50 内，越界由 400 的错误码文案提示用户去设置页改，而不是应用侧悄悄改掉配置）。Key 来自设置页的 `web_search_api_key(provider_type="DeepSeek")`，空值 / `"Disable"` 时**提前返回说明、不发请求**（否则只会拿到一句 `authentication_failed`）。响应按 `res.content.decode("utf-8")` 取（同 SearXNG，`res.text` 的 charset 探测会误判中文）。
  - **DeepSeek 错误码文案**：`ERROR_HINTS_DEEPSEEK` 把 400/401/402/408/413/429/500/504 映射成可操作说明（官方文档明确区分「等后重试 / 先充值 / 别重试」三种处置）；无 `response` 的网络异常（超时、DNS）没有状态码可映射，退回 `请求失败: {异常类型}: {文本}`。
  - **DeepSeek 不做反爬 / 跳转还原**：JSON API 没有挑战页与跳转链，∴ 没有 `antibot_check_deepseek` 与 `unwrap_redirect_deepseek`。条数由请求体 `count` 决定，∴ `http_content_format_keyword_deepseek(content, base_url)` **没有第三个形参**（`max_results`），这是它与其余三个解析器唯一的签名差异。
    - **DeepSeek 解析器的展示格式（与其它引擎不同构）**：每条是一个多行块，且**按 `rerank_score` 降序重排**（`list.sort` 稳定，同分保持接口顺序；分数缺失/非数字用 `-inf` 兜底排到最后）。格式（外层四反引号仅为文档嵌套，实际是三反引号 `text`）：
      ````text
    1. `Score: 2.46` [title](url)
       - authority: 3
       - date: 2026-06-01 08:00
       - snippet（短摘要，折成一行）
       ```text
       summary（长摘要，保留原始换行）
       ```
      ````
    - **续行统一缩进 3 空格**：CommonMark 里列表项续行（含围栏代码块）必须对齐内容起始列，少缩进会被解析成列表外的普通段落。
    - **围栏长度自适应**：`fenced_text_block` 取「正文最长反引号串 + 1」且至少 3，summary 自带 ``` 时不会提前闭合。
    - 字段口径：`rerank_score` 保留 2 位小数（缺失 `未知`）；`authority` 走 `format_authority_deepseek`（`-1`/非整数→`未知`）；`date` 走 `format_date_deepseek`（UTC RFC 3339 → 本地时区 `%Y-%m-%d %H:%M`，裸时间按 UTC 解释，缺失/非串/解析失败→`未知`）；`snippet` 空→`-`；`summary` 空→代码块内 `-`。`site_name`/`site_icon`/`content` 不渲染。
    - **丢条目**：缺 `title` 或 `url` 的条目直接丢（编号列表的意义是可点开），全丢光走 `handle_keyword_no_result`。这与「不丢条」的旧口径相反——现按字段裁剪 + 排序，不再强调条数守恒。
  - **DuckDuckGo 反爬页**（HTTP 202 + `challenge-form` / `anomaly.js` / `anomaly-modal` 标记）在解析前由 `HTML_Utils.antibot_check_ddg` 拦下：返回 `请求失败: DuckDuckGo 返回反爬验证页 ...`（仍是普通字符串，不抛异常），并 `logger.warning` 记录状态码 / 最终 URL / 原始内容前 4000 字符。
  - **零结果**（SERP 结构一个条目都没命中）统一走 `HTML_Utils.handle_keyword_no_result`：`logger.warning` 记原始内容（`RAW_LOG_MAX_CHARS = 4000`），返回 `未获取到搜索结果: 页面结构未匹配 ...`，不再静默回退通用抽取（骨架文本对模型是纯噪声）。
  - **结果条数上限（三个 HTML 引擎统一）**：`http_request_get_with_keyword` 读一次 `ProfileUtils.web_search_max_number()`（设置页滑块 1–20，默认 10），作为第三个位置参数传给解析器；三个 `http_content_format_keyword_<engine>` 都在**产出 `lines` 后**用 `if len(lines) >= max_results: break` 截断（用已产出条数而非扫描下标，跳过无效条目时不会少给结果）。解析器形参 `max_results` 无默认值、工具层也不做兜底：真实取值始终来自配置，滑块 `min=1` 保证不会传 0/负数。Bing / DDG 的 HTML SERP 没有可靠的每请求条数参数（`count` 常被忽略），∴ 一律在解析层截断。DeepSeek 不在此列——它在 `http_request_get_with_keyword` 内的独立分支里把同一个配置值当请求体的 `count` 用（服务端截断），解析层不再二次截断。
  - `http_request_get_with_url` 只走 `http_content_format_url` 通用正文抽取；HTML → 纯文本用 `BeautifulSoup`（不用正则），保留绝对化链接，返回上限取 `web_search_max_length()`（默认 128000 字符）。

### 搜索引擎的分层归类（新增引擎照此命名）

一个引擎在 `HTML_Utils` 里对应一组**同一后缀**的成员；`<engine>` 取 `WEB_SEARCH_ENTRY` 的键（小写，工具内 `strip().lower()` 归一化后再查表）。命名风格为**主体在前、引擎后缀收尾**，与 `build_blk_*` / `callback_*` 的 Subject-First 一致：新增引擎只是往同名层里加一行，不需要另起命名体系。

| 层 | 成员（以 `duckduckgo` 为例） | 职责 | 何时必需 |
|---|---|---|---|
| 入口 | `WEB_SEARCH_ENTRY["duckduckgo"]` | SERP URL 模板，`{keyword}` 占位（`searxng` 另有 `{base_url}`，由配置提供；`deepseek` 无占位，关键词走请求体） | 必需 |
| 链接还原 | `unwrap_redirect_ddg(url)` | 解 SERP 跳转链（Bing base64 / DDG `uddg`），解不出原样返回 | 仅 SERP 包跳转时 |
| 反爬 | `ANTIBOT_MARKERS_DDG` + `antibot_check_ddg(content, status_code)` | 挑战页特征常量 + 判定；**状态码与 body 双判**（中转代理可能改写状态码） | 仅该引擎会反爬时 |
| 解析 | `http_content_format_keyword_ddg(content, base_url, max_results)` | SERP → Markdown 编号列表（`searxng` 吃 JSON，不是 HTML）；`max_results` 截断条数 | 必需 |
| 取数 | `http_request_get_with_keyword` 内的 `if engine == "<engine>":` 分支 | **仅当引擎不是 GET SERP 时**才需要（`deepseek` 是唯一一个）：就地发请求、就地处理错误码，再交给解析层。`LC_Tools` 不为此新增方法 | 仅非 GET 引擎 |
| 错误码 | `ERROR_HINTS_<ENGINE>` | 状态码 → 可操作说明的字典，在取数层的 `except` 里查表 | 仅该引擎有明确错误码语义时 |

- **反爬必须先于解析**：挑战页里没有结果条目，一旦让解析层兜底就只剩页面骨架——DDG 的说明文字全在 `<form id="challenge-form">` 内，会被 `SKIP_TAGS` 连表单一起丢掉（现场症状：工具输出只有两行 `DuckDuckGo`）。
- **零结果兜底只有一份**：各引擎解析出 0 条时一律调 `handle_keyword_no_result(engine, ...)`，不要再写"回退通用抽取"。
- **分层判据**：引擎私有的才带 `<engine>` 后缀；跨引擎共用（`RAW_LOG_MAX_CHARS` / `WEB_SEARCH_ENGINE_DEFAULT` / `handle_keyword_no_result`）保持无后缀，避免退化成"每个引擎一套"。常量用大写缩写引擎名（`ANTIBOT_MARKERS_DDG`），函数用 `WEB_SEARCH_ENTRY` 的键（`antibot_check_ddg`）——同一引擎两种写法并存不是笔误。
- **新增引擎清单**（漏一项就少一层防护）：`WEB_SEARCH_ENTRY` 键 → `http_content_format_keyword_<engine>(content, base_url, max_results)`（必须实现 `max_results` 截断；**例外**：条数由请求参数决定的引擎如 `deepseek` 不接该形参）→ `antibot_check_<engine>` + `ANTIBOT_MARKERS_<ENGINE>` + 工具层反爬分支（命中即 `return "请求失败: ... 反爬验证页"`）→ 必要时 `unwrap_redirect_<engine>` → `EndPoints.runtime["web_search_engine"]` 下拉选项。SearXNG 只实现了「入口 + 解析」两层，并额外要求：入口需要配置提供的 `{base_url}`、未配置时提前返回说明、`EndPoints.runtime["web_search_support_api_url"]` 含该引擎（设置页才允许编辑地址）。DeepSeek 走「取数 + 入口 + 解析 + 错误码」四层，同样没有反爬/跳转层，额外要求：`EndPoints.runtime["web_search_support_api_key"]` 含该引擎（设置页才允许编辑 Key）、Key 未配置时提前返回说明、在 `http_request_get_with_keyword` 里加一条分派。
- **非 JSON vs 零结果的文案分界**：SearXNG / DeepSeek 的响应体解析不出 JSON 属"取错了东西"，返回 `请求失败: <引擎> 返回内容不是合法 JSON ...`；JSON 合法但 `results` 为空（SearXNG 还要算上"全被过滤"）才走 `handle_keyword_no_result`（`未获取到搜索结果`）。
- 测试：`tests/test_lc_tools_web_search.py`（离线，覆盖反爬判定 / 正常结果解析 / 零结果日志截断 / SearXNG JSON 解析与 URL 组装 / 三引擎结果条数截断与配置透传 / DeepSeek 请求体与鉴权头、count 原样透传配置、不过滤语义、非法 JSON、空 Key、错误码文案）。

## 工具层（`src/utils/`）

| 工具 | 文件 | 职责 |
|---|---|---|
| `ConfigUtils` | `config.py` | 读写 `app_path_data/config.yaml`：模型服务商（`model_providers`）及其模型 |
| `ProfileUtils` | `config.py` | 读写 `app_path_data/profile.yaml`：语言、默认模型、思考强度、`chat_view` 宽度等用户偏好 |
| `CacheUtils` | `cache.py` | `tmp_msgs` 初始化/删除、`app_path_data/tmp_msgs_state.yaml` 镜像（`status` / `reason` / `detail`）、剪切板截图与附件图片（`app_path_temp/clipboard/`） |
| `FileDataUtils` | `data.py` | 读写 `app_path_data/{sort_chat,sort_agent}.yaml`（会话顺序/标题），带内存缓存 |
| `LanguageUtils` | `i18n.py` | 从 `src/locales/{lang}.yaml` 加载扁平 key-value 翻译 |
| loguru | `logging.py` | 双 sink：stderr `TRACE` + `app_path_data/logs/app.log` `DEBUG`（`10 MB` 轮转、保留 10 份历史、UTF-8、`diagnose=False`）；`setup_file_logging` / `install_exception_hooks` 于 `main.py` 模块级接线 |

- `ConfigUtils`：`models_list_enable()` 返回 `["<provider>/<model_name>", ...]`（只含已启用 provider）；`providers_dict()` 返回**内部字典引用**（原地修改才会写回）；`provider_api_url/key/type` 读写单个字段，`provider_models_add/edit/del` 维护模型列表。
- `ProfileUtils`：`default_model(type)` 在 provider 被禁用时返回 `None`；`language()` 会同步 `EndPoints.runtime["app_language"]`；`language_set()` 同时重载 `LanguageUtils`。
- `CacheUtils`：截图文件名 `<session_prefix>_screenshot_<n>.png`，选择的附件图片为 `<session_prefix>_picked_<n>_<原文件名主干>.png`，都按前缀隔离且**统一存为 PNG**（`image_save_png` 是两者共用的转存实现）；附件栏靠 `clipboard_image_get` 按前缀列出 `.png` 即可同时覆盖两种来源；`tmp_msgs_del` 只在 `status` 为 `None/stop/error` 时真正删除（`aborted` 会保留缓存）。
- `FileDataUtils`：`data_read` 首次读文件后缓存在 `app_data_dict`，文件不存在时自动 `data_init` 建空列表。
- `logging.py`：**日志不能写在 exe 旁边**（bundle 只读）。文件 sink 落 `EndPoints.runtime["app_path_log"]` = `<app_path_data>/logs/app.log`，路径在 `main()` 启动摘要里打印。打包版的 stderr 被 Flet 接到 `getApplicationCacheDirectory()/console.log`（`build/flutter/lib/main.dart`），**下次启动会覆盖、系统也可能清理**，只适合即时排查，不要用它查历史。`diagnose=False` 刻意关闭：开启会把局部变量（含 api_key / 请求头）写进日志。

### 配置文件形状

`app_path_data/config.yaml`（dev 回退时为 `storage/conf/config.yaml`）：

```yaml
general_settings:
  language: zh_cn            # 当前未被实际读取（语言以 profile.yaml 为准）
model_providers:
  <provider_name>:
    api_url: http://<host>:<port>/v1
    api_key: sk-****
    api_type: OpenAI          # OpenAI / Ollama
    enable: true
    models:
      - model_id: xxx
        model_name: yyy
        model_feats: {vision: true, embed: false, reranker: false}
```

`app_path_data/profile.yaml`（dev 回退时为 `storage/conf/profile.yaml`）：

```yaml
general_settings: {language: zh_cn}
default_models:
  chat_model: <provider>/<model_name>
  agent_model: null
  summary_model: null
  translation_model: null
chat_view: {lv1_view_width: 250}
reasoning_level: {chat: Auto, agent: Auto}   # Off / Low / Medium / High / Auto
```

`general_settings` 里的网页搜索相关键（**只在用户改过设置后才出现**，缺键由 `.get()` 兜底）：

| 键 | 读取方 | 说明 |
|---|---|---|
| `web_search_engine` | `ProfileUtils.web_search_engine()` | 显示名（`Bing` / `DuckDuckGo` / `SearXNG`），工具内 `strip().lower()` 归一化后查 `WEB_SEARCH_ENTRY` |
| `web_search_api_url` | `ProfileUtils.web_search_api_url()` | 仅引擎在 `web_search_support_api_url` 中时返回真实值，否则返回 `"Disable"`；填基础地址或完整 `/search` 端点均可 |
| `web_search_proxy` | `ProfileUtils.web_search_proxy()` | 开关；开启但 `proxy_address` 为空时直连（只记 warning） |
| `proxy_address` / `proxy_ignore` | 同名字段 | 代理地址与忽略规则，两个抓取工具共用 |
| `web_search_max_length` | `web_search_max_length()` | 仅 `http_content_format_url` 截断用（默认 128000） |
| `web_search_max_number` | `web_search_max_number()` | keyword 检索的结果条数上限，三个 HTML 引擎统一在解析层截断，DeepSeek 作为请求体 `count`（默认 10，设置页滑块 1–20） |
| `web_search_api_key_<provider>` | `web_search_api_key(provider_type)` | 按供应商分键的 API 认证，仅引擎在 `web_search_support_api_key` 中时返回真实值，否则返回 `"Disable"` |

## 配置管理策略

目标用户是自己（懂 LLM 的开发者），不做防御性编程。配置异常（YAML 解析失败、key 缺失）的处理原则：

- **当前做法：** `logger.error` 警告后直接返回，**不自动重置**。`conf_init()` 只在文件首次缺失时调用。
- **未来计划：** 异常时自动备份旧配置（带时间戳 `config.yaml.bak.20260101`）再生成默认配置，设最大备份保留数、超限清理最旧的。

## Flet 陷阱（布局 / 更新 / 定位）

### `ft.IconButton` padding 默认值

`IconButton` 默认 `padding=8`，加上 `icon_size=24`，最小触摸区域被约束到 **48×48**。缩小按钮时必须同步清零 `padding`，否则内部图标被 8px 边距挤偏。

```python
ft.IconButton(ft.Icons.EDIT, icon_size=18, width=24, height=24, padding=0)
```

### `ft.TextField` 不会按内容定宽：用 0×0 测量块

`TextField` 不设 `width` 时，Dart 侧硬编码 `BoxConstraints.tightFor(width: 300)`（`flet-1.0.5/lib/src/controls/textfield.dart:384`），与文字内容无关。想「按标题文字自适应宽度」只能自己量：

```python
# 1. 测量块: 与 TextField 同字体同字号, 0x0 + 裁剪 => 不占位不可见, 但仍参与布局
measure_text = ft.Text(value=title, size=13, weight=ft.FontWeight.BOLD,
                       no_wrap=True, size_change_interval=0,
                       on_size_change=cls.callback_title_width_measure,
                       data={"title_block": title_textfield})
measure_block = ft.Container(width=0, height=0,
                             clip_behavior=ft.ClipBehavior.HARD_EDGE,
                             content=ft.Row(controls=[measure_text]))
# 2. 回调里把实测宽度写回 TextField.width
textfield.width = min(max(int(e.width) + PADDING, MIN), MAX)
```

- **`Row` 给子控件无界主轴宽度** ⇒ `no_wrap=True` 的 `Text` 报出的 `e.width` 就是单行自然宽度（实测 `新话题`=39.8 / `按钮`=26.5 / `Hello world`=73.8，size 13 bold）
- 外层 `Container(width=0, height=0, clip_behavior=HARD_EDGE)` 只裁显示，**不影响测量**（实测 `w=39.8 h=0.0`）
- **纯 Python 估算不可行**：ASCII 字宽差异极大（`W`≈13.3px / `i`≈3.95px），估宽会偏窄把字裁掉。估算只用于首帧（避免先渲染 300px 再跳变），真实值由 `on_size_change` 覆盖
- 测量块是 `Row` 的兄弟节点，**必须 `spacing=0`**，否则默认 10px 间距凭空多出一段空隙
- 程序化改 `TextField.value` **不触发 `on_change`** ⇒ 自动总结 / 外部改写后要显式同步测量块的 `value`（`ChatHeader.title_width_sync`）
- **`TITLE_WIDTH_PADDING` 是「框比字宽多少」的唯一旋钮，且必须等于 `2 × 单侧内边距 + 光标余量`**：单侧内边距 = `content_padding.horizontal` + `inputGap`（Flutter 在 `filled=True` 且非 outline 边框时补 `_kInputExtraPadding = 4`，见 `flutter/lib/src/material/input_decorator.dart:2644`）。现取 `content_padding.horizontal=4` ⇒ 单侧 8 ⇒ `TITLE_WIDTH_PADDING = 18`（= 2 × 8 + 2），左 8px / 右 10px。
  - ⛔ 文字是左对齐（`text_align` 默认 `START`），常量若大于 `2 × 单侧内边距`，多出来的部分**全部堆在右侧**（历史症状：`content_padding=8` + `PADDING=32` ⇒ 左 12 / 右 20）。改任一项都要同步另一项。
  - 末尾的 `+2` 是**光标余量**：光标宽 2px，若余量为 0（`PADDING = 2 × 单侧`）光标正好顶到输入区右边界，单行 TextField 会横向滚动把左侧文字推出可视区（症状：点进去文字被裁）。∴ 严格对称（`PADDING = 16`）与「光标不裁字」不可兼得，现取 18 让右侧多 2px。
  - 次要误差：TextField 的 `text_style` 会 merge Material 3 `bodyLarge` 的 `letterSpacing: 0.5`，而测量块 `ft.Text` 默认 0 ⇒ 真实文字略宽于测量值。现已在 `text_style` 显式补 `letter_spacing=0` 消除该误差。
  - 外层 `Container` 的 `margin` 现为 `left=0, right=0`（曾为 `left=1`，会让框整体右偏 1px）。
- **`TITLE_WIDTH_MAX` 是真正的截断点**：超长标题（如 `有参数可调，设置 \`maximum_spend_logs_retention_period: "60d"\`。` 自然宽 290px）会撞上限被截断。现取 **600**，覆盖绝大多数标题
- 生效实现：`ChatHeader.build_blk_title_textfield` / `callback_title_width_measure`

### ⛔ 程序化改 `TextField.value` 会把光标放末尾 → 单行 TextField 横向滚动 → 左侧文字被裁

**症状**：宽度明明够，文字却从左边被裁掉（`新话题-123` 显示成 `话题-123`、`LangChain工具调用变更集中` 显示成 `gChain工具调用变更集中`）。看起来像「宽度算小了」，实际是**文字被推出可视区**。

**机制**（`flet-1.0.5/lib/src/controls/textfield.dart:196-211`）：

```dart
if (_value != value) {
  _value = value;
  _controller.value = TextEditingValue(
    text: value,
    selection: TextSelection.collapsed(offset: value.length),  // 光标放末尾
  );
  _selection = _controller.selection;
}
var selection = widget.control.getTextSelection("selection", minOffset: 0, maxOffset: _controller.text.length);
if (selection != null && selection != _controller.selection) {
  _controller.selection = selection;   // Python 侧有值才覆盖
}
```

单行 TextField 在光标位于末尾且内容超出可视宽度时会**自动横向滚动到光标处**，左侧文字因此被推出可视区。

**修法**：显式传 `selection=ft.TextSelection(base_offset=0, extent_offset=0)`，把光标钉在开头。

**但常驻 `(0,0)` 会引入新 bug**：宽度自适应每敲一个字都会重建 TextField（`callback_title_width_measure`），常驻 selection 会让光标每次都跳回开头。所以必须**分阶段**：

| 时机 | 动作 |
|---|---|
| 构造期 | `selection=cls._title_selection()`（钉开头） |
| `on_focus` | `e.control.selection = None`（交还光标控制权） |
| `on_blur` | `e.control.selection = cls._title_selection()`（钉回开头，否则长标题失焦后仍显示尾部） |
| 程序化改 `value` 后 | 同样设 `(0,0)`（`common.py::msg_title_summary_chat` 自动总结路径） |

- `_handleControllerChange`（`textfield.dart:170-187`）在 selection 变化时 `updateProperties({"selection": ...})` 回写 Python 侧 ⇒ **每次程序化改 value 后都要重新设**，否则第二次改值又滚到末尾
- 判据：`selection` 归零解决的是「文字被推出可视区」，与宽度余量是两件事。`TITLE_WIDTH_PADDING` 只决定「框比字宽多少」，且必须等于 `2 × 单侧内边距 + 光标余量`（见上一节），否则余量全堆在右侧
- 生效实现：`ChatHeader._title_selection` / `callback_title_focus` / `callback_title_edit`；实测：`+12` 宽度下不设 selection 时 `新话题-123` 显示成 `话题-123`，设 `(0,0)` 后完整显示

### `PopupMenuButton` 菜单宽度：默认受 280px 上限约束

默认宽度约束 `BoxConstraints(minWidth: 112, maxWidth: 280)`，宽度由内容驱动且最大 280px。要菜单与按钮等宽必须显式覆盖：

```python
ft.PopupMenuButton(
    content=ft.Container(..., width=300),
    size_constraints=ft.BoxConstraints(min_width=300, max_width=300),  # 映射到 Flutter constraints
    items=[...],
    menu_position=ft.PopupMenuPosition.UNDER,
)
```

- `ft.BoxConstraints` 字段为 snake_case：`min_width` / `max_width`
- 若按钮宽度会变（跟随窗口/板块），改用 `on_size_change` 动态同步
- 用于手动实现"下拉选择器"（替代无法限高的 `Dropdown` / 效果差的 `DropdownM2`）

### `PopupMenuButton` 悬浮默认提示（"Show menu"）

不设 `tooltip` 时悬浮会显示默认提示；**禁用方法：显式传空字符串 `tooltip=""`**。

- `tooltip` 是基类 `Control` 的继承属性（[文档](https://flet.dev/docs/controls/control)），各控件页面不单列，属正常
- 机制：Flet 给底层 Flutter 传 `tooltip: null` → Flutter 回退默认 `showMenuTooltip`；设 `tooltip=""` 后内层默认提示被隐藏

### `ft.FilePicker` 等 Service：构造即注册，**必须有强引用**

`Service`（`FilePicker` / `Clipboard` / `StoragePaths` ...）在 `__post_init__` 里用 `context.page` 自动注册到 `Page._services`，但 `Session.after_event` 每次事件结束都会调 `ServiceRegistry.unregister_services()`，**按 `sys.getrefcount` 把没人引用的 service 摘掉**（3.13 阈值 `> 4`）。

- ∴ 需要跨多次调用复用的 service（如 `ChatInput.file_picker`）必须存成类属性 / 实例属性，不能每次 `ft.FilePicker()` 临时创建
- 构造必须在事件回调内（`context.page` 在 `Session.dispatch_event` 里 `set`，跨 `await` 有效）

### `ft.Markdown` 的换行 / 代码块

- Markdown 把单个 `\n` 当软换行折叠成空格；用户输入的换行必须走 `MessageUtilsCommon.format_user_msg_markdown`（行尾补两个空格），或改用 `ft.Text(selectable=True)`。
- 围栏代码块（三反引号 / 三波浪线）内部原样渲染，不要补硬换行。
- `ft.Markdown` 会把 `<...>` 当 HTML 吞掉，错误详情这类原始文本用 `ft.Text`。
- `code_theme` 是**整张替换**、不是覆盖预设：Dart 侧 `parseMarkdownCodeTheme` 把传进来的 map 原样交给 `HighlightView`，缺失的 token 拿不到 style（回落根样式）→ 哪怕只微调一个 token（如 diff 的 `addition`/`deletion`）也得把整张调色板抄全。现用 `MessageUtilsCommon.format_markdown_code_theme()`（Gist 调色板 + 半透明 diff 底色）。
- 自定义主题**必须显式给 `root`**（`bgcolor` 白底 + `#333333` 字）：flet 自带的 `lib/src/controls/highlight_view.dart` 在 `root` 缺失时回落 `colorScheme.surfaceContainerHighest`（灰底）/ `onSurfaceVariant`（灰字），不是白底黑字 → 代码块整块变灰。别用「pub 上 flutter_highlight 回落白底」的结论套 flet 这份 patched 实现。
- 代码块里 span 的 `bgcolor` 必须带 alpha：`TextSpan` 底色画在 Flutter 文本选中高亮**之上**，不透明底色会让 diff 增删行选中后完全看不出选中（`#1A55A532` ≈ 10%）。

### 滚动列里的 `expand`

`ft.Column(scroll=...)` 的主轴无界，子控件上的 `expand=True` 既撑不起高度也不撑宽度。横向铺满靠 `horizontal_alignment=ft.CrossAxisAlignment.STRETCH`。

**右对齐不要用 `ft.Row(...)` 包一层**（旧结论，已被实测推翻）：`ft.Row` 会给子控件**无界主轴宽度**，长文本因此不换行直接溢出。正确做法见下一节。

### 消息块宽度：贴身 vs 铺满 —— `Container.alignment` 会先吃满父级

**`Container.alignment` 非 `None` ⇒ 容器先占满父级可用宽度，再在里面摆 content。**
`flet/controls/material/container.py` 文档原文：非 `None` 时该容器会 *expand to fill the available space from its parent*。所以「用 `alignment=ft.Alignment.CENTER_RIGHT` 让内容右对齐」的写法会把**整个容器**拉成整行宽 —— `user_msg` 绿条铺满整行正是这个原因（`common.py` 旧版 `user_msg_body`）。

宽度只由「父级交叉轴给紧约束还是松约束」决定：

| 层级 | 设置 | 效果 |
|---|---|---|
| `chat_body` 的 Column | `horizontal_alignment=STRETCH` | 给**直接子控件**紧宽度 W |
| `user_msg` 外层 Column | `horizontal_alignment=END` | 给孩子 **loose(0..W)** ⇒ 可收缩，且靠右 |
| 气泡 Container | **不设 `alignment`** | 内容按最长行收缩；长文本到 W 才换行 |

- `ft.Markdown` 自己就能收缩，**不需要**换 `ft.Text`（实测短句 40px vs 42px，差值只是 padding / 边框）
- ⛔ 只把外层交叉轴改成 END、气泡仍带 `alignment` → 仍是整行（alignment 一票否决交叉轴，实测）
- ⛔ `ft.Column(intrinsic_width=True)` 再包一层在这里**完全等价于不包**（逐项数值一致），别当保险用
- 判据口径：`on_size_change` + `size_change_interval=0`，把标签塞 `control.data` 后 `print(e.width)` → 终端读客观像素宽度（截图肉眼判断不可靠）；⚠️ 首轮渲染在字体加载前，数值偏小，取字体就绪后的第二轮
- 生效实现见 `MessageBlockCommon.build_blk_user_msg`（探针脚本已清理，结论保留在本节）

### `ExpansionTile` 的边框与高度

`ExpansionTile` 自身不能直接画边框，用 `shape` / `collapsed_shape=ft.RoundedRectangleBorder(side=..., radius=...)`。`tile_padding` / `dense` 控制行高；`maintain_state=True` 防止展开后重建闪烁。思考块用 `ft.Text` 的 `on_size_change` 把自然高度 `min` 到上限，外层 `Column(scroll=HIDDEN, auto_scroll=True)` 跟随。

### `ReorderableListView`

用 `show_default_drag_handles=False` + 每项自带 `ft.ReorderableDragHandle`，`on_reorder` 里对**后端数据**和**界面 controls** 各做一次 `pop` + `insert`（模型列表若不手动同步会出现界面与配置不一致）。`insert(index, value)` 是移动语义，不要用交换。

### `ft.Row(wrap=True)`：子控件会被拉满整行，必须给内层 Row 加 `tight=True`

附件栏用 `ft.Row(wrap=True)` 换行，但 **wrap 给子控件的是有界宽度约束**，内部若再套一个 `ft.Row`（附件 chip 的「文本 + 删除按钮」就是这种结构），该 Row 会撑满整个 run → 单个附件占满一行（实测 664px vs 贴身 194px）。

- 普通 `Row`（非 wrap）给子控件**无界**约束，内层 Row 撑不满 ⇒ 看起来正常，切到 wrap 才静默变样
- 修法：内层 `ft.Row(..., tight=True)`。实测 `tight=True` 在 wrap / 非 wrap 下都贴身
- ⚠️ `flet/controls/core/row.py` 的文档把 `tight` 写反了（原文说 True = 占满可用宽度），且「仅在 wrap 为 False 时生效」也不成立
- 生效实现：`InputCommon.build_blk_input_attachment` / `build_blk_input_attachments`

### `ListTile` 局部更新

Flet 1.0.x 下直接替换整个 `ListTile` 有时不刷新；只改某个字段（如 `trailing`）后调用 `control.update()` 更稳（见 `callback_provider_switch_btn_toggle`）。

### 控件 self-reference：构造表达式内读自己 → 必须两段式

在控件自己的构造表达式里读它自己的名字，不是风格问题，是**硬报错**：

```python
# ❌ UnboundLocalError: cannot access local variable 'ai_msg_blk'
ai_msg_blk = ft.Container(
    ft.Column(controls=[
        ft.IconButton(..., data={"blk_obj": ai_msg_blk}),   # 读自己
    ])
)
```

机制：方法体内出现赋值 → 编译期把该名定为**局部变量** → 参数求值阶段它尚未绑定。不是拿到 `None`，是直接抛异常。

**规避：先建壳 → 再填 content**（`build_blk_user_msg` / `build_blk_ai_text_finally` 的实际写法）：

```python
ai_msg_blk = ft.Container(data={...}, padding=...)   # 先绑定
ai_msg_blk.content = ft.Column(controls=[... data={"blk_obj": ai_msg_blk} ...])
```

只要 `data` / 闭包 / 回调参数要引用控件自身，就该两段式。备选（不推荐）：先塞 `None` 占位再回填 —— 需要额外持有子控件变量，比两段式啰嗦。

### `page.update()` 是「立刻 diff 并下发」，不是打标记

`Page.update()` → `session.patch_control(page)`，同步把当前状态推给客户端。因此**同一回调里多次赋值 + 中途 update** 会出问题：

```python
# ❌ 客户端停在第 1 步的中间态
controls = controls[:a]; page.update()      # 推到「删了一半」
controls = controls[:b]                      # 服务端已变, 客户端不知道 → 观感是「点了没用」
```

规则：**先算完最终值，再赋值一次、update 一次**。

### 控件定位用 `is`，不要用 `==`

`ft` 控件是 dataclass，`==` 走**值比较**（`ref` 是 `InitVar`，不参与比较）。两轮内容完全相同的块**值相等**，用 `==` 会命中靠后的那一个 → 截断 / 删除位置就错了。跨块定位一律 `control is target`。

### ⛔ 流式更新只能改属性，不能替换 / 增删列表项

**`controls[i] = 新控件` 的代价是「整列重建」，不是「换一个元素」。** 已踩（2026-11-05，工具调用参数流式时整窗疯狂闪烁）：

| 环 | 事实 |
|---|---|
| 1 | Python diff（`flet/controls/object_patch.py::_compare_lists`）对无 `key` 的控件按 `("id", id(obj))` 匹配；新对象 ⇒ key 不匹配 ⇒ 对该列表发 **remove + add**，不是对某个属性的 `replace` |
| 2 | Dart 侧（`flet-1.0.5/lib/src/models/control.dart::Control.applyPatch`）remove/add 的 `node.control` 是**拥有该 list 属性的控件** ⇒ `notify()` ⇒ 整个列表控件子树重建；而 `replace` 一个标量属性的 `node.control` 是属性所属的那个控件 ⇒ 只重建它 |
| 3 | 重建时 `ColumnControl.build` 重新 `buildWidgets`，于是**同一列里每条消息都重新 build**，不止被改的那条 |
| 4 | `ImageControl.build` → `utils/images.dart::ResolvedAssetSource.from` 对 base64 / data URI **每次都重新 `base64.decode`**，产出新的 `Uint8List` → `MemoryImage` 的键（按 `Uint8List` 身份比较）每帧都不同 → **ImageCache 必然 miss，PNG 反复解码** |

- 症状具两面性：**有 base64 截图时**是整窗闪烁 / CPU 飙升；**没有截图时**同一条路径照样整列重建，只是便宜到看不出来
- 正确写法（与 `consume_reasoning` / `consume_text` 一致）：块只建一次，之后 `blk.content.subtitle.value = ...`、`blk.content.title.controls[1].value = ...`，再刷新界面
- 已落地：`chat_body.consume_tool_calls_args`（原先每个 args chunk 都 `controls[-idx] = build_blk_ai_tool_call(...)`）
- 同类高危动作：`controls.insert(...)` / `controls.remove(...)` / 整体重排 —— 只要发生在流式路径上，都必须先确认列表里有没有 base64 图片
- 换来的连带好处：副标题改属性后不再重建，`ExpansionTile` 的展开态与滚动位置不会被重置，也不需要 `maintain_state=True`

#### 补充（2026-11-05 第二轮）：`append` 同样整列重建，白闪要靠 `gapless_playback` 挡

改成「原地改属性」后仍然「参数流式时白闪一下」。用探针（见下）确认 patch 已经干净：

```
block-level: [[0, {'content': [1, {'subtitle': [2]}]}], [Replace, 2, 'value', 'args2']]   # 只有 1 个 replace
column-level: [[0]]                                                                        # 无任何操作
```

∴ 残留的白闪**不在 diff 里**，而在「每次新增块」这一次性结构变化上：

| 事实 | 说明 |
|---|---|
| `append` ⇒ add 操作 | Dart `applyPatch` 的 add 分支固定 `node.control.notify()`，`node.control` 是拥有 `controls` 的 **Column** |
| Column notify ⇒ 整列 rebuild | `ColumnControl.build` → `buildWidgets` → 列里**每个** `ControlWidget` 都重新 build |
| Image 重新 build ⇒ 重新 decode | base64 → 新 `Uint8List` → 新 `MemoryImage` |
| `gapless_playback=False`（默认）⇒ **白一帧** | Flutter `Image.didUpdateWidget` 在 provider 变化时把 `_imageInfo = null`，等解码完再显示 |
| `gapless_playback=True` ⇒ 不白 | 保留上一帧直到新图就绪 |

- 结论：**含 base64 的 `ft.Image` 在本项目的消息列表里必须 `gapless_playback=True`**，这不是可选优化
- 每轮 append 次数固定（思考首块 / 每个工具块 / 正文首块），所以现象是「闪一下」而不是持续闪烁
- 想连解码开销也消掉，只能让图片源变成**本地文件路径**（`Image.file` → `FileImage(path)`，ImageCache 的 key 是路径，重建也命中）。注意 web 端 `images_web.dart::getAssetSrc` 不支持本地文件，需按 `page.web` 回退

#### 探针：离线确认 patch 里到底有什么操作

```python
import msgpack
from flet.controls.base_control import BaseControl
from flet.controls.object_patch import ObjectPatch
from flet.messaging.protocol import configure_encode_object_for_msgpack

encoder = configure_encode_object_for_msgpack(BaseControl)
msgpack.packb(root, default=encoder)          # 递归建立 __prev_* 快照（必须走 msgpack，手动 encoder(root) 只处理顶层）
# ... 修改控件 ...
patch, added, removed = ObjectPatch.from_diff(node, node, control_cls=BaseControl)
print(patch.to_message(), added, removed)     # 看有无 add/remove，还是只有 Replace
```

### 流式刷新用「块级 update」，不要整页 `page.update()`

`BaseControl.update()`（`flet/controls/base_control.py`）= `page.update(self)` → `session.patch_control(self)`，**只对这一个控件子树做 diff**，不再遍历整棵 page 树；Dart 侧只会 notify 被改属性所属的那个控件。`consume_tool_calls_args` 已改用 `tgt_blk.update()`。

两个必须兜底的边界（否则会被 `except` 吞成「本轮 error」或直接崩）：

| 场景 | 现象 | 处理 |
|---|---|---|
| 块是**本次回调新建**的 | `_parent` 由首次 `patch_control` 才设置 ⇒ `update()` 抛 `RuntimeError: ... must be added to the page first` | 该次用整页 `page.update()`（顺带完成首次序列化，`__prev_classes` 快照才建立） |
| 块已被移出控件树（切会话重建面板） | 同上抛 `RuntimeError` | `try/except RuntimeError` → 退回整页刷新 + `logger.warning` |

- 前提：块必须已序列化过一次（`__prev_*` 快照存在），否则 diff 走不到嵌套字段 → 这就是「首建必须整页刷新」的真正原因
- 块级 update 只减少**服务端 diff 范围与客户端 notify 范围**，消不掉布局链路的抖动（见下节）

### 流式副标题封成单行，避免高度重排

块级 update 之后仍剩的轻微抖动来自布局：副标题文本逐 chunk 变长 → `Text` 高度变 → `ExpansionTile` 尺寸变 → `chat_body` 的 Column 重排 + `auto_scroll` 跳底。
修法：副标题 `ft.Text` 一律 `max_lines=1` + `overflow=ft.TextOverflow.ELLIPSIS` ⇒ 高度恒定，刷新只重绘这一个 Text。
判据：**流式刷新的控件必须尺寸恒定**，宽度/高度随内容变的控件放在流式路径上就会持续重排。

### 流式副标题一律用「截断预览」

`MessageUtilsCommon.format_tool_call_args_preview(raw_args, max_chars=200)`：归一化（dict → JSON 文本）+ 折叠全部空白（含换行）+ 超长保留头部 + `" …"`。完整参数仍存 `aimsgs` / checkpointer，界面只显示预览。理由：副标题每个 chunk 都刷新，长度直接决定布局重排代价；且部分网关/端点**每个 delta 重复下发完整 args 快照**，按 `prev + v` 拼接会平方级膨胀（现场见到的 `{"keyword": ...}` 重复 6 次）。`consume_tool_calls_args` 现用 `v.startswith(prev_args)` 识别快照并整体覆盖。

## LangChain 注意事项

LangChain OpenAI 不支持 Non-standard response fields（`reasoning_content` / `reasoning` / `reasoning_details`）。本项目**不改 site-packages**，而是在 `src/cores/lc_hotfix_openai.py` 用子类覆盖 `_convert_chunk_to_generation_chunk`（等效 README 的 Patch ①）。

- **发送侧 Patch ② 已无需再做**：`langchain_openai` 的 `_get_request_payload` 会在出站时剔除 `reasoning` / `tool_call` / `invalid_tool_call` 块。
- **思考块必须带合并键 `"lc_reasoning_0"`（`REASONING_BLOCK_INDEX`），不能用整数 `0`**：
  - 作用：多段思考在累积成最终 `AIMessage` 时被 `merge_lists` 合并成一个块，否则每个 delta 各存一块（`merge_lists` 只认 int 或 `lc_*` 字符串作合并键，∴ 必须带 `lc_` 前缀）。
  - 用整数 `0` 会与**同一条消息里第 1 个工具调用撞桶**：v3 桥（`langchain_core/language_models/_compat_bridge.py::chunks_to_events`）按块自带的 `index` 归桶，而 OpenAI 的 `tool_calls` index 从 `0` 开始。
  - 撞桶后果（实测 langchain-core 1.8.1）：第 1 个工具调用拿不到自己的 `content-block-start`，而 `id` / `name` **只放在 start 上**（`tool-call-delta` 仅带 `args`）∴ 它的增量被整体丢弃 → `message.tool_calls` 里没有它 → `ChatBody.consume_tool_calls_args` 不建块 → **流式期间该工具块不显示，从会话列表重进（读库重渲染）才出现**；同时思考块被工具块顶掉（落库的 AIMessage 丢思考）。
  - 该 bug 在 1.8.1 仍存在（上游 `_iter_protocol_blocks` 的桶键仍是裸 `index`，其 docstring 只把它列为「当前集成碰不到」的 fragility）。`REASONING_BLOCK_INDEX` 同时符合上游约定，故上游将来改成 `(块类型, index)` 也不会失效。
- **同一 delta 同时带 `reasoning_content` 与 `tool_calls` 时，热修复跳过改写**：否则 content 变成 list，v3 管线走 Responses 分支，本 delta 的工具增量会从事件流消失（代价是丢掉这一小段思考，远小于工具流断掉的后果）。
- **`astream.tool_calls` 需要 `ToolCallTransformer`**：langgraph 1.2.22 起它不再默认注册，`astream_events(version="v3")` 默认只有 `values` / `messages` / `lifecycle` / `subgraphs`。`langchain.agents.create_agent` 会自动注册（本项目走它），手写 `StateGraph.compile()` 必须显式 `transformers=[ToolCallTransformer]`，否则访问 `run.tool_calls` 抛 `AttributeError`。
- **`astream.tool_calls` 的 `output` 形态**：`call` 是 `ToolCallStream`，稳定字段 `tool_call_id` / `tool_name` / `input` / `output` / `error`；`output` 实测 1.2.22 是 `ToolMessage`，但历史上出现过裸返回值。∴ 回填时匹配块一律用 `call.tool_call_id`，**不要读 `output.tool_call_id`**；`format_tool_msg_markdown` 用 `getattr(tool_msg, "content", tool_msg)` 兼容两种形态。
- **`message.tool_calls` 的 `args`**：v3 的 `tool-call-delta` 只下发**本 chunk 的增量字符串片段**（已不再有 dict 形态，故 `consume_tool_calls_args` 只按 `str` 处理）；但部分网关**每个 delta 重复下发同一份完整快照**。∴ ① 直接赋值会丢掉前面的参数（症状：参数只显示 `}`）；② 一律 `prev + v` 又会平方级重复（症状：同一段 JSON 在副标题里重复累积）。现行规则：`v.startswith(prev_args)` ⇒ 视为快照、整体覆盖，否则拼接；统一用 JSON 文本存在 `aimsgs[*]["args"]`（`msg_aborted_save` / `build_blk_ai_tool_call` 都按这个口径取）。`name` / `id` 在后续 chunk 里可能是 `None`，不要覆盖首次拿到的值。
- 已知遗留：content 变为 list 后，后续纯文本 delta 可能以裸字符串 append，应用侧读回时由 `MessageUtilsCommon.format_ai_msg_content` 归一化。
- **v1 content block**：`reasoning` / `text` / `tool_call` 是当前读写的统一形状；写入中止消息时显式带 `response_metadata.output_version="v1"`，避免再次按 provider 规则翻译。
- **`aupdate_state` 必须显式 `as_node="model"`**：checkpoint 的 `versions_seen` 可能同时有 model / tools，LangGraph 推断会抛 `InvalidUpdateError: Ambiguous update`。
- **删除消息 / 删除最近一轮**：`{"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *keep]}`，`keep` 恒为前缀；`REMOVE_ALL_MESSAGES` 的重设语义见 `callback_msg_retry` 注释（`callback_msg_delete` 同款）。
- **中止补写**：`tool_calls=[]` 必须留空；复用半成品 AIMessage 的 `id` 才能原地替换。
- 测试：`tests/test_lc_hotfix_openai.py`（离线，含 v3 契约、思考块撞桶回归与基线对照）。

## 目录结构

| 路径 | 说明 |
|---|---|
| `pyproject.toml` | 依赖与 Flet 打包配置（`[project]` / `[dependency-groups]` / `[tool.flet]`） |
| `src/main.py` | 入口（`ft.run`），绑定 `page`、初始化各 View / 工具 / `LCAgents`，注册键盘事件 |
| `src/endpoints.py` | `EndPoints` 通信枢纽（ref / View / runtime / tmp_msgs） |
| `src/views/` | 视图层（main / navigation / settings / chat） |
| `src/components/` | 组件工厂（含 `common.py` 无状态积木层） |
| `src/cores/` | 智能体核心层（`LCAgents` / `LC_Tools` / `HotfixChatOpenAI`） |
| `src/utils/` | 工具层（config / cache / data / i18n / logging） |
| `src/locales/*.yaml` | 扁平 key-value 翻译文件（en, zh_cn） |
| `src/assets/` | 各平台应用图标 `icon.png`，由 `[tool.flet]` 打包使用 |
| `tests/` | `test_lc_hotfix_openai.py`（15 项）+ `test_lc_tools_web_search.py`（50 项），纯离线；**被 .gitignore 忽略** |
| `storage/conf/` | **回退位置**：`FLET_APP_STORAGE_DATA` 缺失时 config.yaml / profile.yaml 落这里；正常 dev（`flet run`）数据在 `src/.flet/storage/data/`，运行时自动生成 |
| `storage/data/` | **回退位置**：`sort_chat.yaml` / `sort_agent.yaml`（预留给 agent）/ `tmp_msgs_state.yaml` / `checkpointer.db` |
| `storage/temp/` | **回退位置**：`clipboard/` 剪切板截图临时文件（正常 dev 走 `src/.flet/storage/temp/`） |

## 依赖

Python >= 3.13（与 `pyproject.toml` 的 `requires-python` 一致）。依赖与打包配置统一在 `pyproject.toml`（`[project].dependencies` 运行依赖 / `[dependency-groups].dev` 开发依赖 / `[tool.flet]`），安装步骤见 [README.md](./README.md)。

运行依赖：`flet` / `langchain` / `langchain-core`（直接 import，需显式声明下限）/ `langchain-openai` / `langchain-ollama` / `langgraph` / `langgraph-checkpoint-sqlite` / `deepagents` / `PyYAML` / `loguru` / `pillow` / `requests` / `aiosqlite` / `beautifulsoup4`。

## 当前缺口 / 已知问题

- `docs` 页只有导航占位，没有内容视图。
- deep agent（agent 界面 / `agent_main` / `agent_translation` / `state_graph_agent_update`）未接入。
- 复制按钮（`callback_msg_copy`）与添加附件按钮（`build_blk_input_tool_add_attachments` → `callback_add_attachments`）均已可用；标题刷新按钮（`build_blk_title_rename` 无 `on_click`）仍为占位。
- `msg_aborted_save` 未判断 `agent_chat is None`，会走到 `aupdate_state` 抛 `AttributeError` 并被 `except` 吞掉 → aborted 内容静默不入库。
- `msg_update_stream` 正常结束分支直接取 `aimsgs[-1]`；模型没有产出任何块时会 `IndexError`。
- `MessageUtilsCommon.msg_title_summary_chat` 要求 `last_user_msg` / `last_ai_msg` 同时存在，缺失时已改为 `logger.warning` + `return`（不再走 `UnboundLocalError` 被吞的旧路径）。防重入标记位 `EndPoints.tmp_title_summarizing` 的形状是**守卫/置位在 `try` 之外 + `finally` 复位**：守卫的 `return` 绝不能经过 `finally`（会清掉正在进行那一轮的标记位 → 并发重复总结），复位用 `pop(..., None)`。模型调用经 `asyncio.to_thread` 执行，之后的界面渲染留在主线程。且只在标题仍是 `new_session` 时才会被调用，删除不会把已有标题改回去。发送路径不读标题总结，所以「库里只剩一条 HumanMessage 仍能继续对话」是正常的（实测确认）。
- `ProfileUtils.default_model` 对已删除的 provider 会 `AttributeError`（配置异常未做防御，符合当前策略）。
- **dev 与打包版的依赖必须同版本**：`pyproject.toml` 的 `>=` 下限就是 dev `.venv` 实测通过的版本（langchain 1.5.0 / langchain-core 1.8.1 / langchain-openai 1.8.0 / langgraph 1.2.22 / langgraph-checkpoint-sqlite 3.1.3 / deepagents 0.7.39）。历史上 dev 1.6.9 与打包版 1.7.4 并存，导致「流式工具块丢失」这类问题只在打包版复现；**改动依赖时先把 `.venv` 升到同一版本并跑通 `pytest`，再 `flet build`**。
- README 的运行路径与手工 patch 说明已过时，以本文件 + `src/cores/lc_hotfix_openai.py` 为准。

## 杂项

- **无 lint / typecheck 工具链**；测试用 pytest（`[tool.pytest.ini_options]`），当前 `tests/test_lc_hotfix_openai.py` + `tests/test_lc_tools_web_search.py`。
- 键盘事件在 `src/main.py`：`Shift+Enter` 发送（仅当发送按钮为 `SEND` 图标）、`Ctrl+V` 粘贴剪贴板图片；两者目前都只认 `session_id_chat_current`，agent 接入时需放宽。
- `.gitignore` 忽略 `storage/`、`tests/`、`.flet/`、`build/`、`.idea/`、`.vscode/`。
- ⛔ **不要在已有代码仓库里跑 `flet create .`**：它会覆盖 `src/main.py` 与 `.gitignore`。
- `LCAgents` 位于 `EndPoints.runtime["lc_agents"]`；`chat` 视图、`agent`（deep agent）核心仍在积极重构中。
