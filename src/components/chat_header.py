import flet as ft
from endpoints import EndPoints
from components.common import MessageUtilsCommon
from utils.logging import logger


class ChatHeader:
    """
    标题组件
    """

    # 标题框宽度: 由「文字自然宽度 + 内边距」决定, 上下限防止过窄 / 过长
    TITLE_WIDTH_MIN = 40
    TITLE_WIDTH_MAX = 600
    # 文字自然宽度之外还要补的余量 = 左右内边距之和 + 光标余量
    # 单侧内边距 = content_padding.horizontal (4) + inputGap (4) = 8
    #   - inputGap: Flutter 在 filled=True 且非 outline 边框时补的 _kInputExtraPadding
    #     (flutter/lib/src/material/input_decorator.dart:2644)
    # 文字是左对齐 (text_align 默认 START), 常量若大于 2 × 单侧内边距,
    # 多出来的部分会全部堆在右侧 -> 右侧留白比左侧宽
    # 因此 content_padding 与 TITLE_WIDTH_PADDING 必须成对修改: 18 = 2 × (4 + 4) + 2
    # 末尾的 +2 是光标余量: 光标宽 2px, 若余量为 0 则光标正好顶到输入区右边界,
    # 单行 TextField 会横向滚动把左侧文字推出可视区 (症状: 点进去文字被裁)
    # 取 16 则左右严格对称 (各 8px), 但光标会被裁 2px
    TITLE_WIDTH_PADDING = 18

    @classmethod
    def _title_selection_reset(cls) -> ft.TextSelection:
        """
        构造期 / 程序化改值后的光标位置: 钉在开头
        https://flet.dev/docs/controls/textfield#flet.TextField.selection
        https://flet.dev/docs/types/textselection/

        Note:
        - 程序化改 value 后 Flutter 会把光标放到末尾 (textfield.dart:196-211)
          单行 TextField 会横向滚动到光标处, 左侧文字被推出可视区
          -> 例如:「新话题-123」显示成「话题-123」

        - 每次返回新实例: 控件属性会被 Flet 内部读写, 不共享同一个对象

        - 只在「未获得焦点」时保留; 
          -> 用户点进输入框后由 callback_title_focus 清成 None
             否则每次重建都会把光标强制拉回开头 (宽度更新每敲一个字都会重建 TextField)
        """
        return ft.TextSelection(base_offset=0, extent_offset=0)

    @classmethod
    def _title_width_estimate(cls, title: str) -> int:
        """
        标题框的初始宽度估算

        Note:
        - 只用于首帧: 真实宽度由 callback_title_width_measure 实测后覆盖
        - 不估算的话首帧会走 Dart 侧默认的 300px, 再跳回真实宽度 (肉眼可见的闪一下)
        - 估算值偏大偏小都无所谓, 只影响首帧观感
        """
        width = sum(13 if ord(ch) > 0x2E80 else 7.2 for ch in title)
        return min(max(int(width) + cls.TITLE_WIDTH_PADDING, cls.TITLE_WIDTH_MIN), cls.TITLE_WIDTH_MAX)

    @classmethod
    def _title_width_sync(cls, textfield, title: str):
        """
        标题文本被外部改写后, 同步测量块以重新定宽

        Args:
        - textfield: 标题的 ft.TextField (即 build_blk_header 挂进 header 容器 data["title_textfield"] 的那份)
        - title:     新的标题文本

        Note:
        - 直接改 TextField.value 不会触发 on_change, 所以外部改写后必须显式调这里
        - 调用方: callback_title_change (键入) / callback_title_edit (失焦兜底)
        - 注意: MessageUtilsCommon.msg_title_summary_chat 里有一份等价的内联实现
          (common 层不得反向 import components, 否则成环)
        """
        measure_text = (textfield.data or {}).get("measure_text")
        if measure_text is None or measure_text.value == title:
            return
        measure_text.value = title
        try:
            measure_text.update()
        except RuntimeError:
            page = EndPoints.root["page"]
            if page is not None:
                page.update()

    @classmethod
    def build_blk_title_textfield(cls, session_id: str, title: str):
        """
        标题的 TextField 对象 + 宽度测量块

        Args:
        - session_id: 会话ID
        - title:      标题

        Return:
        - dict[str, ft.Control]
          - "title_block":   Container(TextField), 标题输入框的外层容器
          - "measure_block": 0x0 裁剪容器, 只用来测量文字自然宽度, 不占位不可见
        - 用 dict 而不是 tuple: 调用方按键取值, 不用猜位置

        Note:
        - 为什么需要测量块:
          - Flet 的 TextField 不会按内容定宽: 不设 width 时 Dart 侧硬编码
            BoxConstraints.tightFor(width: 300) (flet-1.0.5/lib/src/controls/textfield.dart:384)
          - 纯 Python 估算不可行: ASCII 字宽差异极大 (W≈13.3px / i≈3.95px, size 13 bold)
            估宽会明显偏窄把字裁掉

        - 为什么测量块能拿到自然宽度:
          - ft.Text(no_wrap=True) 放在 Row 里, Row 给子控件无界主轴宽度
          - 外面套 width=0/height=0/clip 的 Container 只裁显示, 不影响测量
          - 实测数据见 tests/probe_title_width.py

        - 灰色底的实现逻辑:
          - hover_color:        未获得焦点 & 悬浮时
          - focused_bgcolor:    获得焦点时
          - bgcolor:            默认为透明, 颜色改变由 on_focus / on_blur 来切换

        - 灰色底的实现理由:
          - Flet 的 Flutter 端按 fillColor = fill_color ?? (focused ? focused_bgcolor : bgcolor) 选色
            其中 focused 是 Flutter 端维护的布尔值
            实测鼠标移出后它未必保持 true -> 灰底会消失
          - 因此 on_focus 里把 bgcolor 一起抬高, 两条机制互为兜底 (focused_bgcolor/bgcolor)
          - 不用 on_hover / on_click 事件拼状态
            实测点击落在输入框自身范围内不会失焦

        Dart 三元表达式 (Flutter 端的语言)
        fillColor = fill_color ?? (focused ? focused_bgcolor : bgcolor)
        - ??: 左边是 null 就取右边, 否则取左边
        - ?:  三元表达式: "条件 ? 真值 : 假值"
        """
        title_textfield = ft.Container(
            ft.TextField(
                value=title,
                width=cls._title_width_estimate(title),
                # 表示字段中当前的文本选择或光标位置 -> 设置在开头
                # https://flet.dev/docs/controls/textfield#flet.TextField.selection
                # https://flet.dev/docs/types/textselection/
                selection=cls._title_selection_reset(),
                text_style=ft.TextStyle(weight=ft.FontWeight.BOLD, size=13, letter_spacing=0),
                dense=True,
                multiline=False,
                filled=True,
                bgcolor=ft.Colors.TRANSPARENT,  # 默认为透明
                hover_color=ft.Colors.GREY_200,
                focused_bgcolor=ft.Colors.GREY_200,
                border=ft.NoInputBorder(),
                content_padding=ft.Padding.symmetric(horizontal=4, vertical=5),
                data={"session_id": session_id},    # 后续还会追加 ["measure_text"] = measure_text
                on_focus=cls.callback_title_focus,
                on_blur=cls.callback_title_edit,
                on_change=cls.callback_title_change,
            ),
            margin=ft.Margin(left=0, right=0, top=5, bottom=0),
        )

        # 测量块: 与 title_textfield 同字体同字号
        # -> 0x0 + 裁剪: 不占位、不可见, 但仍参与布局 (Row 给无界主轴宽度)
        measure_text = ft.Text(
            value=title,
            size=13,
            weight=ft.FontWeight.BOLD,
            no_wrap=True,           # 不换行 → 报出的是单行自然宽度
            size_change_interval=0, # 尺寸变化立即上报, 不做节流
            on_size_change=cls.callback_title_width_measure,
            data={"title_block": title_textfield},  # 回调里靠它找到要改的 TextField
        )
        measure_block = ft.Container(
            # 只裁显示, 不影响测量
            width=0, height=0,
            # 保证 0×0 容器里溢出的文字不会画到界面上
            # https://flet.dev/docs/types/clipbehavior/
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            # Row 给子控件无界主轴宽度 ⇒ no_wrap=True 的 Text 报出的 e.width 就是单行自然宽度
            content=ft.Row(controls=[measure_text]),
        )
        # 事件回调里 e.control.data 可以调到 measure_text
        # -> 标题变化时 (手动改名 / 自动总结) 需要同步测量块, 才能重新定宽
        title_textfield.content.data["measure_text"] = measure_text
        return {
            "title_block": title_textfield,
            "measure_block": measure_block,
        }

    @classmethod
    def build_blk_title_rename(cls, session_id: str):
        """
        重新生成标题
        """
        title_rename = ft.Container(
            ft.IconButton(
                icon=ft.Icons.REFRESH,
                padding=0,
                icon_size=20,
                data={"session_id": session_id},
                on_click=cls.callback_title_rename,
            ),
            height=22,
            width=22,
        )
        return title_rename

    @classmethod
    def build_blk_header(cls, session_id: str, title: str):
        """
        组装完整的标题组件
        Args:
        - session_id: 会话ID
        - title:      标题
        """
        title_blks = cls.build_blk_title_textfield(session_id, title)
        title_block = title_blks["title_block"]
        measure_block = title_blks["measure_block"]
        blk_header = ft.Row(
            controls=[
                # 测量块: 0x0 不占位, 只负责把文字自然宽度报回来
                measure_block,
                title_block,
                ft.Container(expand=True),
                cls.build_blk_title_rename(session_id),
            ],
            # spacing=0: 测量块是 0x0 的隐形兄弟节点, 默认 10px 间距会凭空多出一段空隙
            spacing=0,
            margin=ft.Margin.only(right=6),
        )
        # 渲染到界面上
        # 先清后赋: 防「值相等跳过」(机制见 views/chat_view.py::render_lv1 的注释)
        # -> 本处必须做: 测量块的 data 持有 title_block 引用
        #    若赋值被丢弃, 界面挂旧测量块、data 指向旧 TextField
        #    => 宽度写回落在未显示的控件上 (静默错数据)
        header_container = EndPoints.chat["chat_header"].current
        header_container.content = None
        header_container.content = blk_header
        # 把标题控件引用挂到 header 容器的 data 上, 供跨组件定位 (common / chat_list)
        # -> 不要用 controls[i] 索引: blk_header 的子控件顺序会变 (测量块插在最前),
        #    索引错位后赋值会静默落在错误控件上 (data 是 skip_field, 不参与序列化, 无副作用)
        # -> 与刚挂载的 blk_header 同源, 天然满足「ref / 界面 / 强引用三者一致」
        header_container.data = {
            "title_textfield": title_block.content,
            "measure_text": (title_block.content.data or {}).get("measure_text"),
        }

    @classmethod
    def callback_title_change(cls, e):
        """
        标题内容变化 (on_change) -> 同步测量块, 实时重新定宽
        """
        cls._title_width_sync(e.control, e.control.value)

    @classmethod
    def callback_title_focus(cls, e):
        """
        标题 - 获得焦点

        Note:
        - 灰色底的实现逻辑:
            - hover_color:        未获得焦点 & 悬浮时
            - focused_bgcolor:    获得焦点时
            - bgcolor:            默认为透明, 颜色改变由 on_focus / on_blur 来切换
        - 灰色底的实现理由:
            - Flet 的 Flutter 端按 fillColor = fill_color ?? (focused ? focused_bgcolor : bgcolor) 选色
            其中 focused 是 Flutter 端维护的布尔值
            实测鼠标移出后它未必保持 true -> 灰底会消失
            - 因此 on_focus 里把 bgcolor 一起抬高, 两条机制互为兜底 (focused_bgcolor/bgcolor)
            - 不用 on_hover / on_click 事件拼状态
            实测点击落在输入框自身范围内不会失焦

        Dart 三元表达式 (Flutter 端的语言)
        fillColor = fill_color ?? (focused ? focused_bgcolor : bgcolor)
        - ??: 左边是 null 就取右边, 否则取左边
        - ?:  三元表达式: "条件 ? 真值 : 假值"
        """
        # 为了兜底, 这里把 bgcolor 一起抬高, 两条机制互为兜底 (focused_bgcolor/bgcolor)
        e.control.bgcolor = ft.Colors.GREY_200
        # 获得焦点后交还光标控制权: 常驻 selection 会让每次重建都把光标拉回开头
        # -> 宽度更新每敲一个字都会重建 TextField (见 callback_title_width_measure)
        e.control.selection = None
        e.control.update()

    @classmethod
    def callback_title_edit(cls, e):
        """
        标题编辑回调函数

        Note:
        - 由 on_blur 触发 (失焦即保存)
        - 失焦时把 bgcolor 恢复透明; 若此时鼠标仍悬浮, 由 hover_color 提供灰底
        """
        # 获取数据
        new_title = e.control.value
        session_id = e.control.data.get("session_id")
        # 兜底同步测量块: on_change 已覆盖键入路径, 这里覆盖「程序化改值」路径
        cls._title_width_sync(e.control, new_title)
        sessions = EndPoints.runtime["app_util_filedata"].data_read(data_type="sort_chat")
        controls = EndPoints.chat["chat_list"].current.controls
        for i in range(len(controls)):
            if controls[i].data.get("session_id") == session_id and controls[i].title.value != new_title:
                # 更新界面
                controls[i].title.value = new_title
                controls[i].data["title"] = new_title
                # 保存数据
                sessions[i]["title"] = new_title
                EndPoints.runtime["app_util_filedata"].data_save(data_type="sort_chat", data_cont=sessions)
                # 立即刷新列表项
                # 只改 Python 侧属性不会自动同步到 Flutter, 不 update 的话要等下一次整体 flush(如窗口失焦) 才显示新标题
                controls[i].update()
                break
            
        # 失焦: 恢复透明底色
        e.control.bgcolor = ft.Colors.TRANSPARENT
        # 失焦后把光标钉回开头: 键入时光标在末尾, 单行 TextField 会保持横向滚动
        # -> 不重置的话长标题失焦后仍显示尾部, 左侧被裁
        e.control.selection = cls._title_selection_reset()
        e.control.update()

    @classmethod
    def callback_title_rename(cls, e):
        """
        重命名标题
        """
        session_id = e.control.data.get("session_id")
        if session_id is not None:
            EndPoints.root["page"].run_task(MessageUtilsCommon.msg_title_summary_chat, session_id)

    @classmethod
    def callback_title_width_measure(cls, e):
        """
        标题宽度测量回调 (on_size_change)

        Note:
        - e.width 是文字单行自然宽度 (实测值, 见 tests/probe_title_width.py)
        - 只在宽度真的变化时才写回, 避免 on_size_change 自激
        """
        title_block = e.control.data.get("title_block")
        if title_block is None:
            return
        new_width = min(max(int(e.width) + cls.TITLE_WIDTH_PADDING, cls.TITLE_WIDTH_MIN), cls.TITLE_WIDTH_MAX)
        textfield = title_block.content
        if textfield.width == new_width:
            return
        textfield.width = new_width
        # 块级 update 只 diff 这一个控件; 但控件尚未挂到 page 时会抛 RuntimeError
        # -> 退回整页刷新 (机制见 AGENTS.md「流式刷新用块级 update」)
        try:
            textfield.update()
        except RuntimeError:
            page = EndPoints.root["page"]
            if page is not None:
                page.update()