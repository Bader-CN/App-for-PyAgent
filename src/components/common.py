"""
该模块的引入条件:
1. 不得 import 任何 src.components / view / cores 模块, 确保无环
2. 可复用, 同一块 UI 在多处出现
3. 数据和锚点请查看 src.endpoints.py 文件里的内容; 
   本文件 common.py 里只定义类似积木的组件模块, 不包含复杂的业务逻辑(尽可能独立成孤立的模块)
   -> 所有操作尽可能局限于在本类自己, 尽量不要跨越别的组件
"""
import asyncio
import copy
import json
import re
import flet as ft
from endpoints import EndPoints
from utils.logging import logger
from langchain.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage


class AlertCommon:
    """
    AlertCommon - 弹窗提示
    """
    @classmethod
    def alert_model_config_error(cls, message: str):
        """
        弹窗提示: 模型配置错误

        Args:
        - message:  错误消息字符串
        """
        blk_alert = ft.AlertDialog(
            title=ft.Text(EndPoints.runtime["app_util_lang"].translate(key="default_model_config_error")),
            content=ft.Text(EndPoints.runtime["app_util_lang"].translate(key="default_model_config_error_desc") + message),
            actions=[ft.TextButton(EndPoints.runtime["app_util_lang"].translate(key="confirm"), on_click=lambda e: EndPoints.root["page"].pop_dialog())],
            open=True,
        )
        EndPoints.root["page"].show_dialog(blk_alert)

    @classmethod
    def alert_model_config_none(cls):
        """
        弹窗提示: 模型列表为空时提示需要先配置模型
        """
        blk_alert = ft.AlertDialog(
            title=ft.Text(EndPoints.runtime["app_util_lang"].translate(key="default_model_config_none")),
            content=ft.Text(EndPoints.runtime["app_util_lang"].translate(key="default_model_config_none_desc")),
            actions=[ft.TextButton(EndPoints.runtime["app_util_lang"].translate(key="confirm"), on_click=lambda e: EndPoints.root["page"].pop_dialog())],
            open=True,
        )
        EndPoints.root["page"].show_dialog(blk_alert)

class MessageUtilsCommon:
    """
    针对 LangChain AIMessage / ToolMessage / HumanMessage 的通用处理类

    Note:
    - 只负责「消息对象 -> 渲染数据」的归一化, 不创建任何 ft 控件
    - 消息块 (ft 控件) 见 MessageBlockCommon
    """
    @classmethod
    def format_ai_msg_content(cls, ai_msg: AIMessage) -> list[dict]:
        """
        重新格式化 AIMessage 里面的内容

        Note:
        - 正常情况 content 就是内容块列表, 例如 AIMessage 的 content 为:
            [
            {"type": "reasoning", ...}, 
            {"type": "tool_call", ...}, 
            {"type": "text", ...}
            ]
        - 但 content 也可能是纯字符串, 或字符串列表 (例如模型没有开启思考时直接返回正文)
            直接当列表遍历会按字符切分 => 这里统一归一化成内容块列表
        - 归一化后保证: 元素一定是 dict, 且一定带 "type"

        Args:
        - ai_msg: 单条 AIMessage

        Return:
        - list[dict]: 归一化后的内容块列表, 即 AIMessage.content (空 text 块已被剔除)
        """
        # 先统一成列表, 便于后续逐块处理
        src_aimsg_content = ai_msg.content
        if src_aimsg_content is None:                   # 为空值时直接返回
            logger.warning("AIMessage content is None, fallback to empty list.")
            return []
        elif not isinstance(src_aimsg_content, list):   # 非列表: 纯字符串 / 单个内容块, 包一层列表即可
            src_blocks = [src_aimsg_content]
        else:
            src_blocks = src_aimsg_content              # 为列表时, 原封不动

        finish_aimsg_content = []
        for aimsg in src_blocks:
            # 列表里的元素理论上都是 dict, 但旧数据 / 特殊 provider 可能混入纯字符串或其它对象
            # 这里一律视作 text 块, 并把内容转成 str (下游 ft.Markdown(value=...) 只接受 str)
            if not isinstance(aimsg, dict):
                aimsg = {"type": "text", "text": aimsg if isinstance(aimsg, str) else str(aimsg)}
            # 缺 "type" 的 dict 同样按 text 处理, 保证调用方可以安全地取 ["type"]
            elif "type" not in aimsg:
                aimsg = {**aimsg, "type": "text"}
            # text 块: 空内容直接跳过 (工具调用轮 / 思考晚于正文到达时可能混入空串), 非 str 则转 str
            if aimsg.get("type") == "text":
                if not aimsg.get("text"):
                    continue
                if not isinstance(aimsg.get("text"), str):
                    aimsg = {**aimsg, "text": str(aimsg.get("text"))}
            finish_aimsg_content.append(aimsg)

        return finish_aimsg_content

    @classmethod
    def format_tool_msg_markdown(cls, tool_msg) -> str:
        """
        重新格式化 ToolMessage 里面的内容, 用于渲染 Markdown

        Note:
        1. 正常情况 content 是内容块列表, 例如 MCP 工具返回:
           [{"type": "text", "text": "## Search Results ..."}]
           -> 直接把列表交给 ft.Markdown, 界面上会渲染出列表的 repr
        2. 普通工具直接返回字符串
        3. 目前只支持 text 块; 图片 / 文件等后续再处理
           -> 不支持的块只在整条消息上汇总告警一次, 避免逐块刷屏
        4. 入参优先按 ToolMessage 处理, 但不假设一定是:
           实测 langgraph 1.2.22 的 ToolCallStream.output 仍是 ToolMessage,
           但历史上有过「直接透传工具返回值」的版本 (本项目工具返回 str),
           且工具返回 Command 等形态时也会走这里
           ∴ 有 .content 就用 .content, 否则把入参本身当内容, 两种形态都能渲染

        Args:
        - tool_msg: ToolMessage / 工具返回值 (str) / 内容块列表

        Returns:
        - str: 格式化后的文本内容, 用于渲染 Markdown
        """
        # ToolMessage -> 取 content; 其它类型 (str / list) -> 原样当内容
        content = getattr(tool_msg, "content", tool_msg)
        # 不是列表: 原样输出 (普通工具直接返回字符串)
        if isinstance(content, str):
            return content
        # 没有内容: 返回空串, 避免下游 ft.Markdown(value=...) 拿到 None
        if content is None:
            return ""
        # 兜底: content 理论上只会是 str / list
        if not isinstance(content, list):
            return str(content)
        # 如果是列表, 则继续检查里面的内容
        markdown_parts = []
        unsupported_blocks = []
        for block in content:
            # 纯字符串元素: 视作 text 块 (content 的类型允许 list[str | dict])
            if isinstance(block, str):
                if block:
                    markdown_parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if text:
                    markdown_parts.append(text if isinstance(text, str) else str(text))
            # 其余类型 (图片 / 文件 / 嵌入式资源等) 暂时不支持
            else:
                unsupported_blocks.append(block)
        # 汇总告警: 一条 ToolMessage 只打一次
        if unsupported_blocks:
            logger.warning(f"ToolMessage has {len(unsupported_blocks)} unsupported content block(s)!")
            logger.debug(f"unsupported content blocks: {unsupported_blocks}")
        return "\n\n".join(markdown_parts).strip()

    @classmethod
    def format_user_msg_markdown(cls, text: str) -> str:
        """
        将用户输入的纯文本转成 Markdown, 尽量保留原始排版

        Note:
        - Markdown 会把「单个换行」当作软换行折叠成空格, 用户输入的 \n 在界面上看不到效果
        - 这里给每个非空行的行尾补两个空格 (CommonMark 的硬换行语法), 让换行真正生效
        - 围栏代码块 (``` / ~~~) 内部本身就是原样渲染, 不补空格, 避免污染用户内容
        - 已经是硬换行 (行尾两个空格) 或以反斜杠结尾的行不重复补

        Args:
        - text: 用户输入的原始文本

        Return:
        - str: 可直接交给 ft.Markdown 渲染的文本
        """
        # 非字符串 / 空串: 原样返回, 不对非文本内容做二次加工
        if not isinstance(text, str) or not text:
            return text

        # 统一换行符, 避免 Windows 的 \r\n 或旧式 \r 混入
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        finish_lines = []
        in_fence = False        # 是否处于围栏代码块内部
        fence_mark = ""         # 当前代码块的围栏标记 (``` 或 ~~~)
        for line in lines:
            # 围栏代码块的起止行: 允许 ``` 后跟语言名, 故只比较前三个字符
            stripped = line.lstrip()
            if stripped.startswith(("```", "~~~")):
                mark = stripped[:3]
                if not in_fence:
                    in_fence = True
                    fence_mark = mark
                elif mark == fence_mark:
                    in_fence = False
                finish_lines.append(line)
                continue
            # 代码块内部 / 空行 / 已经是硬换行: 原样保留
            if in_fence or not line.strip() or line.endswith(("  ", "\\")):
                finish_lines.append(line)
                continue
            # 其余行: 行尾补两个空格, 使其成为 Markdown 硬换行
            finish_lines.append(line + "  ")
        return "\n".join(finish_lines)

    @classmethod
    def format_tool_call_args_preview(cls, raw_args, max_chars: int = 200) -> str:
        """
        把 Tool Call 的参数压成「单行短预览」, 用于 ExpansionTile 的副标题

        Note:
        - 副标题在流式期间每个 chunk 都要刷新, 文本长度直接决定布局重排的代价
        - 完整参数仍保存在 EndPoints.tmp_msgs / checkpointer, 预览只影响界面
        - 换行/连续空白必须折叠: 副标题是多行参数时会把工具块撑得很高, 且每次都重排
        - 超长时保留**头部**: JSON / 参数源码的开头信息量最高
          (尾部常是某些网关重复下发完整快照留下的残片)

        Args:
        - raw_args:   args 的任意形态 (拼接中的 JSON 文本 / 已解析的 dict / None)
        - max_chars:  预览的最大字符数

        Return:
        - str: 单行预览文本, 超长时以 " …" 结尾
        """
        if raw_args is None:
            return ""
        # 归一化: str 直接用, dict 等序列化后再处理
        if isinstance(raw_args, str):
            text = raw_args
        else:
            try:
                text = json.dumps(raw_args, ensure_ascii=False)
            except (TypeError, ValueError):
                text = str(raw_args)
        # 折叠所有空白 (含换行): 保证副标题只占 1~2 行
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > max_chars:
            return text[:max_chars] + " …"
        return text

    @classmethod
    def format_markdown_style_code(cls):
        """
        格式化 Markdown 代码块样式
        """
        font_family = EndPoints.runtime["app_util_profile"].font_family_code()
        return ft.MarkdownStyleSheet(
            code_text_style=ft.TextStyle(font_family=font_family, size=13),
        )

    @classmethod
    def format_markdown_theme_code(cls):
        """
        格式化 Markdown 代码块高亮主题 (Gist 调色板 + 半透明的 diff 增删底色)

        Note:
        - Flet 的 code_theme 是「整张替换」而不是「覆盖预设」: Dart 侧 parseMarkdownCodeTheme
          把传进来的 map 原样交给 HighlightView, 缺失的 token 拿不到 style (回落 root 的纯文本色)
          -> 想保留 GITHUB_GIST 的配色, 只能把整张调色板抄一遍
          -> 取值来自 highlight.js 9.18 的 github-gist.css (即 GITHUB_GIST 的真实内容)
        - addition / deletion 的底色必须带 alpha: TextSpan 的 backgroundColor 画在 Flutter
          文本选中高亮之上, 不透明底色会让 diff 行选中后完全看不出选中色
        - root 必须显式给白底 + #333333 字: flet 自带的 highlight_view.dart 在 root 缺失时
          回落 colorScheme.surfaceContainerHighest (灰底) / onSurfaceVariant (灰字),
          而不是白底黑字 -> 代码块整块变灰
        """
        # diff 增删行的底色不透明度: 0x1A ≈ 10%; 调大更醒目, 但会开始压住选中色
        diff_alpha = "1A"
        return ft.MarkdownCustomCodeTheme(
            # 代码块容器本体: 与 Gist 预设逐值一致 (缺了就是灰底灰字)
            root=ft.TextStyle(color="#333333", bgcolor="#FFFFFF"),
            # 注释 / 元信息
            comment=ft.TextStyle(color="#969896"),
            meta=ft.TextStyle(color="#969896"),
            # 变量 / 强调 / 引用
            variable=ft.TextStyle(color="#DF5000"),
            template_variable=ft.TextStyle(color="#DF5000"),
            strong=ft.TextStyle(color="#DF5000"),
            emphasis=ft.TextStyle(color="#DF5000"),
            quote=ft.TextStyle(color="#DF5000"),
            # 关键字 / 类型
            keyword=ft.TextStyle(color="#D73A49"),
            selector_tag=ft.TextStyle(color="#D73A49"),
            type=ft.TextStyle(color="#D73A49"),
            # 字面量 / 符号 / 属性
            literal=ft.TextStyle(color="#0086B3"),
            symbol=ft.TextStyle(color="#0086B3"),
            bullet=ft.TextStyle(color="#0086B3"),
            attribute=ft.TextStyle(color="#0086B3"),
            # 小节 / 名称 / 标签
            section=ft.TextStyle(color="#63A35C"),
            name=ft.TextStyle(color="#63A35C"),
            tag=ft.TextStyle(color="#333333"),
            # 标题 / CSS 选择器
            title=ft.TextStyle(color="#6F42C1"),
            attr=ft.TextStyle(color="#6F42C1"),
            selector_id=ft.TextStyle(color="#6F42C1"),
            selector_class=ft.TextStyle(color="#6F42C1"),
            selector_attr=ft.TextStyle(color="#6F42C1"),
            selector_pseudo=ft.TextStyle(color="#6F42C1"),
            link=ft.TextStyle(decoration=ft.TextDecoration.UNDERLINE),
            # 数字 / 字符串
            number=ft.TextStyle(color="#005CC5"),
            string=ft.TextStyle(color="#032F62"),
            # diff: 文字色沿用 Gist, 只把底色换成带 alpha 的
            addition=ft.TextStyle(color="#55A532", bgcolor=f"#{diff_alpha}55A532"),
            deletion=ft.TextStyle(color="#BD2C00", bgcolor=f"#{diff_alpha}BD2C00"),
        )

    @classmethod
    def format_markdown_style_text(cls):
        """
        格式化 markdown 样式文本

        Note:
        - 不传的元素在 Dart 侧走 MarkdownStyleSheet.fromTheme 默认值 (基准 bodyMedium = 14px)
        """
        font_family = EndPoints.runtime["app_util_profile"].font_family_text()
        font_family_code = EndPoints.runtime["app_util_profile"].font_family_code()

        return ft.MarkdownStyleSheet(
            a_text_style=ft.TextStyle(font_family=font_family, size=14),
            p_text_style=ft.TextStyle(font_family=font_family, size=14),
            # 行内代码默认是 11.9px + 内置 monospace, 由 code_text_style 来控制
            code_text_style=ft.TextStyle(font_family=font_family_code, size=13),
            # 以下默认均为 bodyMedium(14), 不覆盖则不受 text 字体控制
            blockquote_text_style=ft.TextStyle(font_family=font_family, size=14),
            checkbox_text_style=ft.TextStyle(font_family=font_family, size=14),
            img_text_style=ft.TextStyle(font_family=font_family, size=14),
            list_bullet_text_style=ft.TextStyle(font_family=font_family, size=14),
            # 表头默认带 w600 字重, 覆盖时需一并保留
            table_head_text_style=ft.TextStyle(font_family=font_family, size=14, weight=ft.FontWeight.W_600),
            table_body_text_style=ft.TextStyle(font_family=font_family, size=14),
            # h1 ~ h6: 96DPI 下 YaHei 粗体在 16px (=12pt) 最稳
            # -> 17~23 是非整 pt 位, 粗体下笔画粗细不匀 (实测); 想再大只能跳 24 (=18pt)
            # -> h1/h2 顶格 16+W_700; h3 起降 W_600 换尺寸梯度 (W_600 下 15/14 不发虚)
            h1_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h2_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h3_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h4_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h5_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
            h6_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
        )

    @classmethod
    def format_markdown_style_tool_call(cls):
        """
        格式化 markdown 样式文本 (针对工具调用)

        Note:
        - 不传的元素在 Dart 侧走 MarkdownStyleSheet.fromTheme 默认值 (基准 bodyMedium = 14px)
        - 本方法与 format_markdown_style_reasoning 目前逐字段相同, 但刻意保持两份独立
          -> 工具结果 / 思考各自演进, 将来按实际效果单独调整, 不要为了去重而合并
        """
        font_family = EndPoints.runtime["app_util_profile"].font_family_text()
        font_family_code = EndPoints.runtime["app_util_profile"].font_family_code()

        return ft.MarkdownStyleSheet(
            a_text_style=ft.TextStyle(font_family=font_family, size=13),
            p_text_style=ft.TextStyle(font_family=font_family, size=13, color=ft.Colors.GREY_600),
            # 行内代码默认是 11.9px + 内置 monospace, 由 code_text_style 来控制
            code_text_style=ft.TextStyle(font_family=font_family_code, size=13),
            # 以下默认均为 bodyMedium(14), 不覆盖会比正文大 1px 且不受 text 字体控制
            blockquote_text_style=ft.TextStyle(font_family=font_family, size=13),
            checkbox_text_style=ft.TextStyle(font_family=font_family, size=13),
            img_text_style=ft.TextStyle(font_family=font_family, size=13),
            list_bullet_text_style=ft.TextStyle(font_family=font_family, size=13),
            # 表头默认带 w600 字重, 覆盖时需一并保留
            table_head_text_style=ft.TextStyle(font_family=font_family, size=13, weight=ft.FontWeight.W_600),
            table_body_text_style=ft.TextStyle(font_family=font_family, size=13),
            # h1 ~ h6: 96DPI 下 YaHei 粗体在 16px (=12pt) 最稳
            # -> 17~23 是非整 pt 位, 粗体下笔画粗细不匀 (实测); 想再大只能跳 24 (=18pt)
            # -> h1/h2 顶格 16+W_700; h3 起降 W_600 换尺寸梯度 (W_600 下 15/14 不发虚)
            h1_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h2_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h3_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h4_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h5_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
            h6_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
        )

    @classmethod
    def format_markdown_style_reasoning(cls):
        """
        格式化 markdown 样式文本 (针对思考)

        Note:
        - 不传的元素在 Dart 侧走 MarkdownStyleSheet.fromTheme 默认值 (基准 bodyMedium = 14px)
        - 本方法与 format_markdown_style_tool_call 目前逐字段相同, 但刻意保持两份独立
          -> 工具结果 / 思考各自演进, 将来按实际效果单独调整, 不要为了去重而合并
        """
        font_family = EndPoints.runtime["app_util_profile"].font_family_text()
        font_family_code = EndPoints.runtime["app_util_profile"].font_family_code()

        return ft.MarkdownStyleSheet(
            a_text_style=ft.TextStyle(font_family=font_family, size=13),
            p_text_style=ft.TextStyle(font_family=font_family, size=13, color=ft.Colors.GREY_600),
            # 行内代码默认是 11.9px + 内置 monospace, 由 code_text_style 来控制
            code_text_style=ft.TextStyle(font_family=font_family_code, size=13),
            # 以下默认均为 bodyMedium(14), 不覆盖会比正文大 1px 且不受 text 字体控制
            blockquote_text_style=ft.TextStyle(font_family=font_family, size=13),
            checkbox_text_style=ft.TextStyle(font_family=font_family, size=13),
            img_text_style=ft.TextStyle(font_family=font_family, size=13),
            list_bullet_text_style=ft.TextStyle(font_family=font_family, size=13),
            # 表头默认带 w600 字重, 覆盖时需一并保留
            table_head_text_style=ft.TextStyle(font_family=font_family, size=13, weight=ft.FontWeight.W_600),
            table_body_text_style=ft.TextStyle(font_family=font_family, size=13),
            # h1 ~ h6: 96DPI 下 YaHei 粗体在 16px (=12pt) 最稳
            # -> 17~23 是非整 pt 位, 粗体下笔画粗细不匀 (实测); 想再大只能跳 24 (=18pt)
            # -> h1/h2 顶格 16+W_700; h3 起降 W_600 换尺寸梯度 (W_600 下 15/14 不发虚)
            h1_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h2_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_700, size=16),
            h3_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h4_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=15),
            h5_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
            h6_text_style=ft.TextStyle(font_family=font_family, weight=ft.FontWeight.W_600, size=14),
        )

    @classmethod
    async def msg_title_summary_chat(cls, chat_session_id: str, e=None):
        """
        消息摘要处理函数 - 针对 chat
        
        Args:
        - chat_session_id:  对应会话ID
        """
        # 判断当前会话是否已经在进行标题总结
        title_summarizing = EndPoints.tmp_title_summarizing.get(chat_session_id, False)
        if title_summarizing:
            logger.warning("title is being summarized, ignore this request.")
            return
        EndPoints.tmp_title_summarizing[chat_session_id] = True

        try:
            # 基于 "会话ID" 获取所有的历史消息
            config = {"configurable": {"thread_id": chat_session_id}}
            if EndPoints.runtime["lc_agents"].state_graph_chat is None:
                EndPoints.runtime["lc_agents"].state_graph_chat_update()
            snapshot = await EndPoints.runtime["lc_agents"].state_graph_chat.aget_state(config)
            messages = snapshot.values.get("messages", [])

            # 获取指定类型的 messages
            last_user_msg = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
            last_ai_msg = next((m for m in reversed(messages) if isinstance(m, AIMessage) and m.text), None)
            # 缺任一条都无法拼出总结输入
            # -> 在这里显式放弃, 避免后面 summary_msgs 未绑定抛 UnboundLocalError 被 except 吞掉
            # -> return 会经过 finally, 标记位照常复位
            if last_user_msg is None or last_ai_msg is None:
                logger.warning(f"missing user/ai message, skip title summary: {chat_session_id}")
                return
            # 拼接消息 - 最后一条 HumanMessage 的文本部分 + AIMessage 最终输出部分
            summary_text = f"User Question: {last_user_msg}; AI Response: {last_ai_msg}"
            # 组装消息
            summary_msgs = [
                SystemMessage(f"You are a helpful assistant, please summarize the conversation in {EndPoints.runtime["app_language"]}, as few as possible under 10 words."),
                HumanMessage(summary_text),
            ]

            # 调用模型并总结标题
            if EndPoints.runtime["lc_agents"].agent_summary is None:
                EndPoints.runtime["lc_agents"].agent_summary_update()

            # 确保话题总结模型不为 None
            if EndPoints.runtime["lc_agents"].agent_summary is not None:
                # invoke 是同步阻塞调用, 直接写在 async def 里会卡住整个 event loop
                # -> 只把「模型调用」挪进线程, 线程内不触碰任何 ft 控件
                # -> 后续界面渲染仍留在主线程
                response = await asyncio.to_thread(EndPoints.runtime["lc_agents"].agent_summary.invoke, summary_msgs)
                summary_title = str(response.text)
                # 渲染界面
                # -> await 期间可能已切页并重建子树, 重新取 ref 并判空
                chat_list = EndPoints.chat["chat_list"].current
                sessions = chat_list.controls if chat_list is not None else None
                for session in sessions or []:
                    if session.data.get("session_id") == chat_session_id:
                        # ft.TextOverflow.CLIP 多余内容裁剪掉
                        # https://flet.dev/docs/types/textoverflow
                        session.title = ft.Text(summary_title, size=12, max_lines=1, overflow=ft.TextOverflow.CLIP)
                        session.data["title"] = summary_title
                        chat_header = EndPoints.chat["chat_header"].current
                        if chat_session_id == EndPoints.runtime["session_id_chat_current"] and chat_header is not None:
                            # 从 header 容器的 data 取标题控件引用 (由 ChatHeader.build_blk_header 挂载)
                            # -> 不要用 chat_header.content.controls[i] 索引: 子控件顺序会变,
                            #    取错控件时赋值会静默落在错误对象上 (不报错、界面不变)
                            header_data = chat_header.data or {}
                            title_textfield = header_data.get("title_textfield")
                            if title_textfield is not None:
                                title_textfield.value = summary_title
                                # 光标钉在开头: 程序化改 value 后 Flutter 会把光标放到末尾,
                                # 单行 TextField 会横向滚动到光标处, 左侧文字被推出可视区
                                # -> 不 import ChatHeader: common 层不得反向依赖 components (import 环)
                                title_textfield.selection = ft.TextSelection(base_offset=0, extent_offset=0)
                                # 同步测量块, 让标题框按新标题重新定宽
                                measure_text = header_data.get("measure_text")
                                if measure_text is not None:
                                    measure_text.value = summary_title
                        break
                EndPoints.root["page"].update()
                # 保持数据 (sessions 数据类型为 list)
                # -> 与上面的界面控件列表区分开, 这里是磁盘数据 (list[dict])
                sessions = EndPoints.runtime["app_util_filedata"].data_read(data_type="sort_chat")
                for idx, session_dict in enumerate(sessions):
                    if session_dict.get("session_id") == chat_session_id:
                        sessions[idx]["title"] = summary_title
                        EndPoints.runtime["app_util_filedata"].data_save(data_type="sort_chat", data_cont=sessions)
                        break

        except Exception as e:
            logger.warning(e)
        finally:
            # 退出标题总结标记位
            EndPoints.tmp_title_summarizing[chat_session_id] = False

    @classmethod
    def session_id_current(cls):
        """
        获取当前的 session_id

        Note:
        - 与 InputCommon.refresh_input_attachments 的识别规则保持一致
        - session_id_chat_current / session_id_agent_current 至多一个非 None
          (停在 docs / settings 时两个都为 None)

        Return:
        - Dict: {"type": "chat/agent", "session_id": str} / None
        """
        chat_id = EndPoints.runtime["session_id_chat_current"]
        agent_id = EndPoints.runtime["session_id_agent_current"]
        # 互斥约定被破坏: 无法判定属于哪个界面, 直接放弃
        if chat_id is not None and agent_id is not None:
            logger.error("mutex violated: both chat and agent session ids are set")
            return None
        elif chat_id is not None:
            return {"type": "chat", "session_id": chat_id}
        elif agent_id is not None:
            return {"type": "agent", "session_id": agent_id}
        else:
            logger.debug("no active session.")
            return None


class MessageBlockCommon:
    """
    通用消息块 (纯渲染, 不持有状态)

    Note:
    - 消息数据归一化见 MessageUtilsCommon
    - 需要回调的块由调用方注入 (本模块不得 import 任何组件, 也不得读写 EndPoints.chat)
    """
    @classmethod
    def build_blk_user_msg(cls, user_msg: list[dict], user_msg_id=None, on_copy=None, on_retry=None, on_delete=None):
        """
        构建一个 User 消息块, 格式参考了如下文档
        https://docs.langchain.com/oss/python/langchain/messages#multimodal

        Args:
        - user_msg:     多模态的用户消息内容, 参考了 HumanMessage 的格式: [{"type": "text", "text": ***}]
        - user_msg_id:  用户消息的唯一标识符, 如果 user_msg 的数据类型为 HumanMessage, 则忽略传入的值, 否则不传则会自动生成

        工具部分的按钮回调函数 - 不传则不绑定 (公共层不反向依赖任何组件, 故由调用方注入)
        - on_copy:      复制按钮的回调
        - on_retry:     重试按钮的回调
        - on_delete:    删除按钮的回调

        Note:
        宽度行为: 短文本只有文字那么宽 (贴右侧), 长文本到面板宽度才换行
        - 由「外层 Column 交叉轴 END + 气泡 Container 不设 alignment」实现
        - 不要给气泡设 alignment: Container.alignment 非 None 时会先吃满父级可用宽度 -> 整行绿
        - 不要用 ft.Row 包消息块: Row 给子控件无界主轴宽度 -> 长文本不换行直接溢出
        - 实测数据见 tests/probe_user_bubble_width.py

        Return:
        - Flet Container 控件对象
        """
        # 提前创建最外层组件, 用于变量引用
        # 交叉轴 END: 让「宽度不足整行的子控件」(气泡) 靠右, 按钮行本就是主轴 END
        # -> 本 Column 从父级拿到紧宽度 (chat_body 的 Column 是 STRETCH)
        # -> 交叉轴非 STRETCH 时子控件拿到的是 loose(0..W), Markdown 会按最长行收缩
        # -> 短句贴身 / 长句到 W 才换行, 两种宽度行为都由这一处决定
        user_msg_blk = ft.Container(
            content=ft.Column(
                spacing=5,
                horizontal_alignment=ft.CrossAxisAlignment.END,
            ),
        )

        # 整理消息
        text = ""
        images = []
        for i in user_msg:
            if i["type"] == "text":
                # 用户输入的是纯文本, 单个 \n 会被 Markdown 折叠成空格
                # -> 先转成带硬换行的 Markdown, 尽量保留原始排版
                text = MessageUtilsCommon.format_user_msg_markdown(i["text"])
            if i["type"] == "image":
                images.append(i["url"])

        # 用户消息体控件
        user_msg_body = ft.Container(
            # 不要设 alignment: 非 None 时 Container 会先吃满父级可用宽度再摆 content
            # -> 气泡变成整行绿 (外层交叉轴是 END 也救不回来, 探针里 B2 已实测)
            # -> 右对齐统一交给 user_msg_blk 内层 Column 的 horizontal_alignment
            mser_msg_md:=ft.Markdown(
                value=text,
                md_style_sheet=MessageUtilsCommon.format_markdown_style_text(),
                code_style_sheet=MessageUtilsCommon.format_markdown_style_code(),
                code_theme=MessageUtilsCommon.format_markdown_theme_code(),
                extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,   # 表格/删除线/任务列表/自动链接
                soft_line_break=True,                               # 对齐 white-space: pre-line
                selectable=True,
                on_tap_link=cls.callback_open_url,
            ),
            padding=ft.Padding.symmetric(vertical=3, horizontal=5),
            border=ft.border.Border.all(width=1, color=ft.Colors.GREEN_200),
            bgcolor=ft.Colors.GREEN_100,
            border_radius=5,
        )

        # 组装组件
        # -> ft.Column.controls 的类型是 list[Control], 塞 None 不会被跳过而是留下一个占位块
        # -> 所以图片行按需构建: 有截图时才造、才 append
        column_controls = []

        # 截图数据
        if images:
            user_msg_images = ft.Row(wrap=True)
            for img in images:
                user_msg_images.controls.append(
                    ft.Image(
                        src=img, 
                        # https://flet.dev/docs/controls/image#flet.Image.fit
                        # https://flet.dev/docs/types/boxfit/
                        fit=ft.BoxFit.SCALE_DOWN,
                        # 必须开启: 图片源是 base64, Dart 侧每次 build 都会 base64.decode 出新的 Uint8List
                        # -> MemoryImage 的 key 按 bytes 身份比较 => 每次 build 都是新 provider
                        # -> Flutter 的 Image 在 provider 变化且 gapless_playback=False 时
                        #    会先把 _imageInfo 置空 => 出现一帧空白 (肉眼看就是"闪一下")
                        # -> gapless_playback=True 会保留上一帧直到新图解码完成, 白闪消失
                        # 前提: 消息列表的任何结构性变化 (append / insert / remove / 替换列表项)
                        # 都会 notify 拥有 controls 的 Column => 整列重建 => 所有 Image 重新 build
                        # 所以这不是可选优化, 而是 base64 图片在这个结构下的必需配置
                        gapless_playback=True,
                    )
                )
            column_controls.append(user_msg_images)

        # 用户消息体 + 操作按钮
        column_controls.append(user_msg_body)
        column_controls.append(
            ft.Row(
                controls=[
                    # 复制按钮
                    ft.Container(
                        content=ft.IconButton(
                            # 默认图标偏瘦, 因此对图标重新进行了缩放
                            icon=ft.Icon(
                                ft.Icons.COPY,
                                size=14,
                                scale=ft.Scale(scale_x=1.1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                            ),
                            padding=0,
                            on_click=on_copy,
                            data={"ft_markdown": mser_msg_md},
                        ),
                        width=20,
                        height=20,
                    ),
                    # 重试按钮
                    ft.Container(
                        # 备选: ft.Icons.AUTORENEW / ft.Icons.REFRESH / ft.Icons.LOOP
                        content=ft.IconButton(
                            # 图标库里没有反方向的, 因此对图标左右翻转了一下
                            icon=ft.Icon(
                                ft.Icons.CACHED,
                                size=18,
                                scale=ft.Scale(scale_x=-1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                            ),
                            padding=0,
                            on_click=on_retry,
                        ),
                        width=20,
                        height=20,
                    ),
                    # 删除按钮
                    ft.Container(
                        content=ft.IconButton(
                            # 默认图标偏瘦, 因此对图标重新进行了缩放
                            icon=ft.Icon(
                                ft.Icons.DELETE_OUTLINE,
                                size=17,
                                scale=ft.Scale(scale_x=1.1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                            ),
                            padding=0,
                            on_click=on_delete,
                            data={"blk_type": "user_msg", "blk_obj": user_msg_blk},
                        ),
                        width=20,
                        height=20,
                    ),
                ],
                alignment=ft.MainAxisAlignment.END,
                spacing=10,
                margin=ft.Margin.only(right=10),
            )
        )

        # 组装所有组件
        user_msg_blk.content.controls = column_controls
        user_msg_blk.data = {"msg_type": "user_msg", "user_msg": user_msg, "user_msg_id": user_msg_id, "lc_run_id": None}

        # 调整日志显示内容
        show_user_msg = copy.deepcopy(user_msg)
        idx = 1
        for msg in show_user_msg:
            if msg["type"] == "image":
                msg["url"] = f"image_{idx}"
                idx += 1
        logger.warning(show_user_msg)
        return user_msg_blk

    @classmethod
    def build_blk_ai_reasoning(cls, reasoning="", lc_run_id=None, blk_status="finish", reasoning_high=50):
        """
        构建一个 AI 思考消息块

        Args:
        - reasoning:        思考内容
        - lc_run_id:        LangChain AIMessage 里面的 Internal tracing/callback ID, Reasoning 包含在 AIMessage 中
        - blk_status:       块状态, finish 表示思考内容已经完成, 其余任何值均属于未完成
        - reasoning_high:   思考块在关闭刷新时的最高高度

        Return:
        - Flet Container 控件对象
        """
        # 设定思考中的相关控件
        #############################################################################
        def _on_reasoning_text_size(e):
            """
            动态调整高度的回调函数
            e.height 为该 Text 的完整自然高, 用 min 封顶到指定高度
            """
            new_h = min(int(e.height or 0), reasoning_high)
            if new_h != reasoning_subtitle.height:
                reasoning_subtitle.height = new_h
                reasoning_subtitle.update()

        # 将 ft.Text 包裹在一个可混动的  ft.Column 中
        reasoning_subtitle = ft.Column(
            controls=[
                # ft.Text 不设 max_lines/overflow, 让它在滚动视图里按完整内容布局
                # 这样 on_size_change 时才能读到 "全文自然高"
                ft.Text(
                    value=reasoning,
                    font_family=EndPoints.runtime["app_util_profile"].font_family_text(),
                    size=11,
                    color=ft.Colors.GREY_600,
                    selectable=True,
                    size_change_interval=0,
                    on_size_change=_on_reasoning_text_size,
                ),
            ],
            scroll=ft.ScrollMode.HIDDEN,    # 隐藏滚动条, 仍可滚动, 用 auto_scroll 跟随
            auto_scroll=True,
            auto_scroll_animation=0,        # token 级流式, 瞬时跳底, 避免动画滞后
            height=reasoning_high,
            margin=ft.Margin.symmetric(horizontal=5, vertical=3),
        )
        #############################################################################

        reasoning_blk = ft.Container(
            ft.ExpansionTile(
                dense=True,
                title=ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.LIGHTBULB_CIRCLE_ROUNDED, size=18),
                        ft.Text(
                            value=EndPoints.runtime["app_util_lang"].translate(key="reasoning") if blk_status != "finish" else EndPoints.runtime["app_util_lang"].translate(key="reason_finish"),
                            size=13,
                        ),
                    ],
                    spacing=3,
                ),
                tile_padding=ft.Padding.symmetric(vertical=0, horizontal=5),
                subtitle=reasoning_subtitle if blk_status != "finish" else None,
                # 展开时隐藏副标题 (正文区已有完整内容), 收缩时恢复
                on_change=cls.callback_reasoning_subtitle_switch,
                controls=[
                    ft.Markdown(
                        value=reasoning,
                        md_style_sheet=MessageUtilsCommon.format_markdown_style_reasoning(),
                        code_style_sheet=MessageUtilsCommon.format_markdown_style_code(),
                        code_theme=MessageUtilsCommon.format_markdown_theme_code(),
                        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,   # 表格/删除线/任务列表/自动链接
                        soft_line_break=True,                               # 对齐 white-space: pre-line
                        selectable=True,
                        on_tap_link=cls.callback_open_url,
                    ),
                ],
                # 保持控件状态, 防止展开后重新渲染引发的闪烁
                maintain_state=True,
                expanded_alignment=ft.Alignment.BOTTOM_LEFT,
                # 交叉轴必须 STRETCH: 默认 CENTER 会让 Column 收缩到最宽行宽度
                # -> Markdown 内部每个段落是独立 widget, 于是每行各自居中 (行首参差不齐)
                expanded_cross_axis_alignment=ft.CrossAxisAlignment.STRETCH,
                # ExpansionTile 控件可以通过这种方式来自己绘制边框
                # 展开时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.shape
                # 收缩时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.collapsed_shape
                shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5),
                collapsed_shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5),
                controls_padding=ft.Padding.symmetric(horizontal=5, vertical=3),
            ),
            data={"msg_type": "reasoning", "lc_run_id": lc_run_id},
        )
        return reasoning_blk

    @classmethod
    def build_blk_ai_tool_call(cls, args_dict, lc_run_id=None):
        """
        构建一个 AI Tool Call 消息块

        Args:
        - args_dict:    Tool Call 的参数字典
        - lc_run_id:    LangChain AIMessage 里面的 Internal tracing/callback ID, Tool Call 的参数包含在 AIMessage 中

        Return:
        - Flet Container 控件对象
        """
        # args 的形态不统一 (流式拼接中的 JSON 文本 / 读库时已解析的 dict),
        # 统一交给 format_tool_call_args_preview 归一化 + 折叠空白 + 截断
        # -> 流式期间本块**不再重建**, 只原地改写 subtitle 的 value
        #   (见 chat_body.consume_tool_calls_args), 故这里的样式必须与原地更新保持一致
        args_text = MessageUtilsCommon.format_tool_call_args_preview(args_dict.get("args"))
        tool_call_blk = ft.Container(
            ft.ExpansionTile(
                dense=True,
                title=ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.BUILD_CIRCLE_ROUNDED, size=18),
                        ft.Text(
                            value=f"{args_dict.get("name")}", 
                            size=13,
                        ),
                    ],
                    spacing=3,
                ),
                tile_padding=ft.Padding.symmetric(vertical=0, horizontal=5),
                subtitle=ft.Text(
                    value=args_text, 
                    font_family=EndPoints.runtime["app_util_profile"].font_family_text(),
                    size=11,
                    color=ft.Colors.GREY_600,
                    # 固定单行 + 省略号: 流式期间参数逐 chunk 变长
                    # -> 不封顶的话 subtitle 高度持续变化 -> ExpansionTile 尺寸跟着变
                    # -> 整个 chat_body 的 Column 重排 + auto_scroll 跳底 -> 视觉抖动
                    # -> 封成单行后高度恒定, 刷新只重绘这一个 Text
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                # ExpansionTile 控件可以通过这种方式来自己绘制边框
                # 展开时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.shape
                # 收缩时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.collapsed_shape
                shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5),
                collapsed_shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5),
                # TOP_LEFT: 工具结果从顶部开始排 (高度自适应, 与 reasoning 的 BOTTOM_LEFT 不同)
                expanded_alignment=ft.Alignment.TOP_LEFT,
                # 交叉轴必须 STRETCH: 默认 CENTER 会让 Column 收缩到最宽行宽度
                # -> Markdown 内部每个段落是独立 widget, 于是每行各自居中 (行首参差不齐)
                expanded_cross_axis_alignment=ft.CrossAxisAlignment.STRETCH,
                controls_padding=ft.Padding.symmetric(horizontal=5, vertical=3),
            ),
            data={"msg_type": "tool_call", "lc_run_id": lc_run_id, "tool_call_id": args_dict.get("id")},
        )
        # 补充结果 (历史补录路径)
        # -> ExpansionTile.controls 声明为 Optional[list[Control]], 必须显式包成 list
        if args_dict.get("tool_result"):
            tool_call_blk.content.controls = [cls.build_blk_ai_tool_call_result(content=args_dict.get("tool_result"))]

        return tool_call_blk

    @classmethod
    def build_blk_ai_tool_call_result(cls, content:str):
        """
        构建一个 Tool Call 的结果块 (展开区里的内容)

        Note:
        - 命名区分两侧: 工具名/参数在 ExpansionTile 的 title/subtitle, 本方法只负责结果
        - 三处渲染路径必须共用本工厂, 否则样式会随「哪条路径渲染」而漂移:
          1. 流式实时回填        -> chat_body.consume_tool_calls_output
          2. 流式中途切走再切回  -> build_blk_ai_tool_call 的 tool_result 分支
          3. 读库重渲染(已结束)  -> chat_list._session_msgs_group_render 第二遍
        - 返回值是单个控件, 挂到 ExpansionTile.controls 时由调用方包成 list
        """
        tool_call_content_blk = ft.Markdown(
            value=content,
            md_style_sheet=MessageUtilsCommon.format_markdown_style_tool_call(),
            code_style_sheet=MessageUtilsCommon.format_markdown_style_code(),
            code_theme=MessageUtilsCommon.format_markdown_theme_code(),
            extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,   # 表格/删除线/任务列表/自动链接
            soft_line_break=True,                               # 对齐 white-space: pre-line
            selectable=True,
            on_tap_link=cls.callback_open_url,
        )
        return tool_call_content_blk

    @classmethod
    def build_blk_ai_text(cls, text="", lc_run_id=None):
        """
        构建一个 AI 消息块 (中间的输出)

        Args:
        - text:         AI 消息内容
        - lc_run_id:    LangChain AIMessage 里面的 Internal tracing/callback ID

        Note:
        不设 expand/expand_loose: 它们只作用于「直接父控件的主轴」
        而本块的父控件是 chat_body 那个滚动 Column (主轴=竖直且无界)
        -> 既不撑宽度, 也不撑高度, 是误导性死代码
        -> 横向铺满由该 Column 的 horizontal_alignment=STRETCH 负责
        -> 实际布局见 chat_view.render_lv2

        Return:
        - Flet Container 控件对象
        """
        ai_msg_blk = ft.Container(
            ft.Markdown(
                value=text,
                md_style_sheet=MessageUtilsCommon.format_markdown_style_text(),
                code_style_sheet=MessageUtilsCommon.format_markdown_style_code(),
                code_theme=MessageUtilsCommon.format_markdown_theme_code(),
                extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,   # 表格/删除线/任务列表/自动链接
                soft_line_break=True,                               # 对齐 white-space: pre-line
                selectable=True,
            ),
            data={"msg_type": "text", "lc_run_id": lc_run_id},
            padding=ft.Padding.symmetric(vertical=3, horizontal=5),
            border=ft.border.Border.all(width=1, color=ft.Colors.GREY_500),
            border_radius=5,
        )
        return ai_msg_blk

    @classmethod
    def build_blk_ai_text_finally(cls, text="", lc_run_id=None, on_copy=None, on_retry=None, on_delete=None):
        """
        构建一个 AI 消息块 (仅针对最后的输出内容)

        Args:
        - text:         AI 消息内容
        - lc_run_id:    LangChain AIMessage 里面的 Internal tracing/callback ID
        
        工具部分的按钮回调函数 - 不传则不绑定 (公共层不反向依赖任何组件, 故由调用方注入)
        - on_copy:      复制按钮的回调
        - on_retry:     重试按钮的回调
        - on_delete:    删除按钮的回调

        Note:
        不设 expand/expand_loose: 它们只作用于「直接父控件的主轴」
        而本块的父控件是 chat_body 那个滚动 Column (主轴=竖直且无界)
        -> 既不撑宽度, 也不撑高度, 是误导性死代码
        -> 横向铺满由该 Column 的 horizontal_alignment=STRETCH 负责
        -> 实际布局见 chat_view.render_lv2

        Return:
        - Flet Container 控件对象
        """
        # 删除按钮的 data 必须持有块自身, 所以需要先建立外壳, 再填 content (两段式, 与 build_blk_user_msg 保持一致)
        ai_msg_blk = ft.Container(
            data={"msg_type": "text", "lc_run_id": lc_run_id},
            padding=ft.Padding.symmetric(vertical=3, horizontal=0),
        )

        # 此时 ai_msg_blk 已绑定, 删除按钮的 data 才能安全地引用它
        ai_msg_blk.content = ft.Column(
            controls=[
                ai_msg_md:=ft.Markdown(
                    value=text,
                    md_style_sheet=MessageUtilsCommon.format_markdown_style_text(),
                    code_style_sheet=MessageUtilsCommon.format_markdown_style_code(),
                    code_theme=MessageUtilsCommon.format_markdown_theme_code(),
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,   # 表格/删除线/任务列表/自动链接
                    soft_line_break=True,                               # 对齐 white-space: pre-line
                    selectable=True,
                    on_tap_link=cls.callback_open_url,
                ),
                ft.Row(
                    controls=[
                        # 复制按钮
                        ft.Container(
                            content=ft.IconButton(
                                # 默认图标偏瘦, 因此对图标重新进行了缩放
                                icon=ft.Icon(
                                    ft.Icons.COPY,
                                    size=14,
                                    scale=ft.Scale(scale_x=1.1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                                ),
                                padding=0,
                                on_click=on_copy,
                                data={"ft_markdown": ai_msg_md},
                            ),
                            width=20,
                            height=20,
                        ),
                        # 重试按钮
                        ft.Container(
                            # 备选: ft.Icons.AUTORENEW / ft.Icons.REFRESH / ft.Icons.LOOP
                            content=ft.IconButton(
                                # 图标库里没有反方向的, 因此对图标左右翻转了一下
                                icon=ft.Icon(
                                    ft.Icons.CACHED,
                                    size=18,
                                    scale=ft.Scale(scale_x=-1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                                ),
                                padding=0,
                                on_click=on_retry
                            ),
                            width=20,
                            height=20,
                        ),
                        # 删除按钮
                        ft.Container(
                            content=ft.IconButton(
                                # 默认图标偏瘦, 因此对图标重新进行了缩放
                                icon=ft.Icon(
                                    ft.Icons.DELETE_OUTLINE,
                                    size=17,
                                    scale=ft.Scale(scale_x=1.1, scale_y=1.0, alignment=ft.Alignment.CENTER),
                                ),
                                padding=0,
                                on_click=on_delete,
                                data={"blk_type": "ai_msg", "blk_obj": ai_msg_blk},
                            ),
                            width=20,
                            height=20,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.START,
                    spacing=10,
                    margin=ft.Margin.only(left=10),
                )
            ],
            spacing=5,
        )
        return ai_msg_blk

    @classmethod
    def build_blk_ai_summary(cls):
        """
        构建一个 AI 中间 思考/工具调用 的总结块
        """
        ai_summary_blk = ft.Container(
            ft.ExpansionTile(
                dense=True,
                title="AI Summary",
                tile_padding=ft.Padding.symmetric(vertical=0, horizontal=11),
                # 添加一个 ft.Column 控件, 因为 ft.ExpansionTile 不支持调整控件的间距
                controls=[
                    ft.Column(
                        margin=ft.Margin.symmetric(horizontal=5, vertical=5), 
                        spacing=5,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    )
                ],
                # ExpansionTile 控件可以通过这种方式来自己绘制边框
                # 展开时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.shape
                # 收缩时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.collapsed_shape
                shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5,),
                collapsed_shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=ft.Colors.GREY_500), radius=5),
                expanded_cross_axis_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            data={"msg_type": "ai_summary", "lc_run_id": None},
        )
        return ai_summary_blk

    @classmethod
    def build_blk_err_msg(cls, reason: str, status="error", errmsg=None, on_retry=None):
        """
        构建一个显示错误的消息块

        Args:
        - reason:   错误的原因概述 (异常首行), 渲染为标题 (最多 3 行)
        - status:   错误的状态, 值可以是 error / aborted
        - errmsg:   错误信息详情 (完整文本), 不传时中止场景用固定文案 / 错误场景复用 reason
        - on_retry: 重试按钮的回调; 不传则不渲染重试按钮 (公共层不反向依赖任何组件, 故由调用方注入)

        Return:
        - ft.Container 控件对象
        """
        # 图标 / 颜色随状态切换: aborted 用橙色警告, error 用红色错误
        is_aborted = status == "aborted"
        accent_color = ft.Colors.ORANGE if is_aborted else ft.Colors.RED

        if is_aborted and errmsg is None:
            errmsg = EndPoints.runtime["app_util_lang"].translate(key="request_was_aborted_desc")
        elif errmsg is None:
            # 错误场景的 reason 本身就是异常首行, 直接复用为详情 (缺省而不是塞一句英文占位)
            errmsg = reason

        # 按钮行: 复制始终存在, 重试按钮依赖调用方注入的回调
        subtitle_controls = [
            # 复制按钮: 用于复制错误详情
            ft.TextButton(
                content=ft.Text(
                    value=EndPoints.runtime["app_util_lang"].translate(key="copy"),
                    style=ft.TextStyle(color=ft.Colors.BLACK, size=12),
                ),
                style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=5)),
                height=26,
            ),
        ]
        if on_retry is not None:
            # 重试按钮: 用于重新发送消息
            subtitle_controls.append(
                ft.TextButton(
                    content=ft.Text(
                        value=EndPoints.runtime["app_util_lang"].translate(key="retry"),
                        style=ft.TextStyle(color=ft.Colors.BLACK, size=12),
                    ),
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=5)),
                    on_click=on_retry,
                    height=26,
                )
            )

        err_blk = ft.Container(
            content=ft.ExpansionTile(
                title=ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.WARNING, size=18) if is_aborted else ft.Icon(ft.Icons.ERROR, size=18),
                        # Row 的主轴是「无界」的: 不给 expand 时 Text 拿不到确定宽度, 只会铺一行然后被裁掉
                        # -> expand=True 让它填满 Row 剩余宽度, 从而按需换行
                        # -> max_lines + overflow: 标题最多 3 行, 超出以省略号收尾 (完整文本在详情里)
                        ft.Text(
                            value=reason,
                            style=ft.TextStyle(color=accent_color),
                            expand=True,
                            max_lines=3,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                    spacing=3,
                    # 标题换行后图标不再与首行居中, 统一贴顶更整齐
                    vertical_alignment=ft.CrossAxisAlignment.START,
                ),
                subtitle=ft.Row(
                    controls=subtitle_controls,
                    alignment=ft.MainAxisAlignment.END,
                    spacing=5,
                ),
                dense=True,
                tile_padding=ft.Padding.symmetric(vertical=0, horizontal=5),
                # ExpansionTile 控件可以通过这种方式来自己绘制边框
                # 展开时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.shape
                # 收缩时: https://flet.dev/docs/controls/expansiontile#flet.ExpansionTile.collapsed_shape
                shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=accent_color), radius=5),
                collapsed_shape=ft.RoundedRectangleBorder(side=ft.BorderSide(width=1, color=accent_color), radius=5),
                # 错误详情: 用 ft.Text 而不是 ft.Markdown
                # -> Markdown 会把单个换行折叠成空格, 并把 <...> 当作 HTML 吞掉 (异常消息里很常见)
                # -> selectable 允许用户选中复制
                controls=[
                    ft.Text(
                        value=errmsg,
                        selectable=True,
                        size=12,
                    ),
                ],
            ),
            data={"msg_type": "err_msg", "lc_run_id": None},
        )
        return err_blk
    
    @classmethod
    def callback_reasoning_subtitle_switch(cls, e):
        """
        思考块 展开/收缩 时同步副标题的可见性

        Note:
        1.展开时正文区 (controls 里的 ft.Markdown) 已经显示完整思考内容
          -> 副标题再显示一遍既是重复, 又把 tile 撑到固定高度
          -> 隐藏 (visible=False) 后 Dart 侧 buildTextOrWidget 返回 null, Flutter 的 subtitle 为 null, 完全不占布局
        2.收缩时恢复显示
          -> 副标题内容由 ChatBody.consume_reasoning 无条件累加, 恒为完整全文, 这里只切可见性, 不碰 value
          -> 因此 MessageBlockCommon 无需读取 EndPoints.tmp_msgs 补算内容, 仍满足无状态准入
        3.不要用 subtitle = None 来隐藏
          -> subtitle 是闭包里持有 _on_reasoning_text_size (on_size_change) 的 ft.Column, 置 None 后无法恢复
          -> 而 "finish" 状态的块本来就没有副标题 (subtitle is None), 此时直接返回
        4.on_change 的 e.data 即点击后的 expanded 状态
          -> Dart 侧 onExpansionChanged 先 updateProperties({"expanded": ...}), 再 triggerEvent("change", expanded)

        Args:
        - e: ft.ExpansionTile 的 on_change 事件
        """
        # "finish" 状态的思考块没有副标题, 展开仅是查看内容
        if e.control.subtitle is None:
            return
        # 展开 -> 隐藏副标题 / 收缩 -> 显示副标题
        e.control.subtitle.visible = not bool(e.data)
        e.control.update()

    @classmethod
    async def callback_open_url(cls, e):
        """
        打开 URL 的回调函数
        - 绑定在 ft.Markdown.on_tap_link 上
        - e.data 就是被点击的 URL

        Note:
        - Flet 1.0.x 移除了 Page.launch_url, 改用 UrlLauncher 服务
        - UrlLauncher 是 Service, 构造时自动注册到当前 page(context.page), 无需手动增删
        - 必须 await: launch_url 是协程, 因此本回调声明为 async
        """
        launcher = ft.UrlLauncher()
        await launcher.launch_url(e.data)


class InputCommon:
    """
    输入面板的通用积木层 (无状态)
    """
    @classmethod
    def build_blk_input_panel(cls, tools: ft.Control):
        """
        输入面板

        Note:
        - 渲染输入面板公共的部分组件

        Args:
        - tools: 工具列控件, 由调用方组装

        Return:
        - ft.Container 控件对象
        """
        # 最外层容器
        input_panel = ft.Container(
            ref=EndPoints.input["input_panel"],
            border_radius=10,
            border=ft.Border.all(),
            margin=ft.Margin(left=0, top=0, right=0, bottom=10),
            padding=ft.Padding.symmetric(horizontal=5, vertical=5),
        )
        # 新建的容器 content 必为 None; 保留先清后赋仅为与仓库内其他装配处保持一致
        input_panel.content = None
        input_panel.content = ft.Column(
            controls=[
                cls.build_blk_input_attachments(),
                cls.build_blk_input_textfield(),
                tools,
            ],
            spacing=5,
        )
        return input_panel

    @classmethod
    def build_blk_input_textfield(cls):
        """
        文本输入的 TextField

        Return:
        - ft.TextField 控件对象
        """
        input_textfield = ft.TextField(
            multiline=True,
            min_lines=2,
            max_lines=6,
            expand=True,
            expand_loose=True,
            dense=True,
            content_padding=0,
            text_size=13,
            border=ft.NoInputBorder(),
            ref=EndPoints.input["input_textfield"],
        )
        return input_textfield

    @classmethod
    def build_blk_input_attachment(cls, file_type: str, file_name: str):
        """
        构建一个附件的显示块

        Note:
        删除动作属于附件栏自身生命周期, 故在此绑定 callback_attachment_del

        Args:
        - file_type:    附件类型, 值可以是 file/image/video/audio
        - file_name:    附件名称

        Return:
        - ft.Container 控件对象
        """
        # 文件名以会话前缀开头, 故按标记位取尾部作为显示名
        # -> 不认识的命名 (未来新增的附件类型) 直接显示完整文件名, 不留下未绑定的 display_name
        if "_screenshot_" in file_name:
            display_name = f"screenshot_{file_name.split('_screenshot_', 1)[-1][:-4]}"
        elif "_picked_" in file_name:
            # <会话前缀>_picked_<序号>_<原文件名主干>.png
            display_name = file_name.split("_picked_", 1)[-1].split("_", 1)[-1][:-4]
        else:
            display_name = file_name
        attachment = ft.Container(
            ft.Row(
                controls=[
                    ft.Text(value=display_name, size=12),
                    ft.IconButton(
                        icon=ft.Icon(ft.Icons.CANCEL, size=13),
                        height=18, width=18,
                        padding=0,
                        data={"type": file_type, "filename": file_name},
                        on_click=cls.callback_attachment_del,
                    ),
                ],
                spacing=0,
                # tight=True 必须显式设置
                # -> 附件栏是 wrap=True 的 Row, 子控件收到的是「有界」宽度约束
                # -> 内层 Row 默认会撑满这个宽度, 单个附件就占满整行 (实测 664px vs 贴身 194px)
                # -> 非 wrap 的 Row 给子控件无界约束时才碰巧贴身, 故切换布局后会静默变样
                tight=True,
            ),
            # 数据外部也保留一份, 这样比较好获取
            data={"type": file_type, "filename": file_name},
            bgcolor=ft.Colors.GREY_300,
            padding=ft.Padding(left=5, right=0, top=0, bottom=0),
            border_radius=5,
            height=20,
        )
        return attachment

    @classmethod
    def build_blk_input_attachments(cls):
        """
        位于文本输入上方的附件栏

        Note:
        - wrap=True: 附件超出可用宽度时换行, 否则多张图片会横向挤压 / 溢出
        - wrap 给子控件的是「有界」宽度约束, 因此 build_blk_input_attachment 里的内层 Row
          必须 tight=True, 否则单个附件会占满整行
        - vertical_alignment 不支持 STRETCH / BASELINE (Flet 会自动回退成 CENTER, 这里用默认值即可)

        Return:
        - ft.Row 控件对象
        """
        input_attachments = ft.Row(
            controls=[],
            ref=EndPoints.input["input_attachments"],
            wrap=True,
            spacing=5,
            run_spacing=5,
        )
        return input_attachments

    @classmethod
    def callback_attachment_del(cls, e):
        """
        删除指定附件文件
        """
        # 获取文件名
        filename = e.control.data["filename"]
        controls = EndPoints.input["input_attachments"].current.controls
        # 针对截图
        if e.control.data["type"] == "image":
            EndPoints.runtime["app_util_cache"].clipboard_image_del(filename=filename)
            for control in controls:
                if control.data.get("filename") == filename:
                    EndPoints.input["input_attachments"].current.controls.remove(control)
                    break

    @classmethod
    def refresh_input_attachments(cls, session_id: str | None = None):
        """
        获取当前会话中的附件信息并显示到输入框里

        Note:
        与 build_blk_input_attachment / callback_attachment_del 同属附件栏的生命周期,
        故一并放在此处

        Args:
        - session_id: 搜索附件的范围是基于哪个会话ID
        """
        # 先取附属到界面上的附件栏
        # -> 附件栏随输入面板重建, ref 可能已被回收 (如等待文件选择框期间切过页)
        # -> 此时直接返回: 附件仍在磁盘上, 切回会话时会再次刷新
        attachments_row = EndPoints.input["input_attachments"].current
        if attachments_row is None:
            logger.warning("input_attachments not available, skip refreshing input attachments.")
            return
        # 清空所有附件控件
        attachments_row.controls.clear()

        # session_id_chat_current / session_id_agent_current 是互斥的关系
        # -> 未显式传入时, 统一交由 MessageUtilsCommon.session_id_current 识别
        if session_id is None:
            session_info = MessageUtilsCommon.session_id_current()
            # 两个都为 None (如停在 docs / settings) 或互斥被破坏: 不渲染附件
            if session_info is None:
                logger.debug("no active session, skip refreshing input attachments.")
                return
            session_id = session_info["session_id"]
        # 截图
        images = EndPoints.runtime["app_util_cache"].clipboard_image_get(session_prefix=session_id)
        if images:
            for filename in images:
                image_blk = cls.build_blk_input_attachment(file_type="image", file_name=filename)
                attachments_row.controls.append(image_blk)
            EndPoints.root["page"].update()