from android.app import Dialog
from android.view import Gravity, View, Window, WindowManager, HapticFeedbackConstants
from android.widget import FrameLayout, LinearLayout, ScrollView, TextView
from android.graphics.drawable import GradientDrawable, RippleDrawable, ColorDrawable
from android.content.res import ColorStateList
from android.graphics import Typeface
from android.os import Build
from android.util import TypedValue
from android.text import SpannableStringBuilder, Spanned
from android.text.style import ForegroundColorSpan, AbsoluteSizeSpan

from org.telegram.messenger import AndroidUtilities, R as R_tg, LocaleController, BuildVars
from org.telegram.ui.ActionBar import Theme
from org.telegram.ui.Components import EditTextBoldCursor, LayoutHelper

from java.lang import Class as JClass, System
from java.lang.ref import WeakReference
from java import jarray, jint, jfloat
from collections import OrderedDict

from base_plugin import BasePlugin, MenuItemData, MenuItemType, MethodHook
from hook_utils import get_private_field, set_private_field
from android_utils import run_on_ui_thread, OnClickListener, log
from client_utils import send_text, edit_message, get_messages_controller
from ui.settings import Header, Text, Divider, Input, Selector
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from typing import Any, List, Dict

__id__ = "todo_list"
__name__ = "Todo List"
__description__ = "[eng] Interactive task lists in chat. Create: attachment menu → Todo List. Toggle: tap task in card. Edit: tap Edit button or long-press message → Todo List. Customize done/pending markers in settings.\n[ru] Интерактивные списки задач в чате. Создать: три точки в чате → Todo List. Отметить: нажать на задачу в карточке. Редактировать: кнопка Edit или зажать сообщение → Todo List. Маркеры настраиваются в настройках."
__author__ = "@itNotMax - @MaxExteraPlugins"
__version__ = "1.5.1"
__icon__ = "MaxExteraPluginsStickers/21"
__min_version__ = "12.10.6"
__app_version__ = ">=12.5.1"
__sdk_version__ = ">=1.4.3.3"

MATCH_PARENT = -1
WRAP_CONTENT = -2
SPAN_EXCL = Spanned.SPAN_EXCLUSIVE_EXCLUSIVE

TODO_PREFIX = "\U0001f4cb"
DEFAULT_DONE = "✅"
DEFAULT_PENDING = "⏳"
TODO_SEP = "━" * 14
MAX_TASKS = 28
MAX_TITLE_LEN = 128
MAX_TASK_LEN = 256
CARD_TAG_PREFIX = "exteraTodoCard|"
HEIGHT_TAG_PREFIX = "todoH_"

_plugin_ref = None
_msg_data_cache = OrderedDict()
_card_heights = OrderedDict()
_cell_height_state = {}
_active_todo_cells = set()
_attached_cell_refs = {}
_MAX_CACHE_ENTRIES = 200

def _to_jint(v):
    u = int(v) & 0xFFFFFFFF
    return u - 0x100000000 if u >= 0x80000000 else u


def _argb(a, r, g, b):
    a = max(0, min(255, int(a)))
    r = max(0, min(255, int(r)))
    g = max(0, min(255, int(g)))
    b = max(0, min(255, int(b)))
    return _to_jint((a << 24) | (r << 16) | (g << 8) | b)


def _rgb_parts(c):
    u = int(c) & 0xFFFFFFFF
    return (u >> 16) & 0xFF, (u >> 8) & 0xFF, u & 0xFF


def _with_alpha(c, alpha_float):
    a = max(0, min(255, int(round(float(alpha_float) * 255.0))))
    r, g, b = _rgb_parts(c)
    return _argb(a, r, g, b)


def _blend_color(c1, c2, ratio):
    ratio = float(ratio)
    inv = 1.0 - ratio
    r1, g1, b1 = _rgb_parts(c1)
    r2, g2, b2 = _rgb_parts(c2)
    return _argb(
        0xFF,
        int(r1 * inv + r2 * ratio),
        int(g1 * inv + g2 * ratio),
        int(b1 * inv + b2 * ratio),
    )


_CLR_WHITE = _to_jint(0xFFFDFBFF)
_CLR_BLACK = _to_jint(0xFF1A1B20)
_CLR_GRAY = _to_jint(0xFF8E9099)
_CLR_BLUE = _to_jint(0xFF3E5AA9)
_CLR_DIVIDER_LIGHT = _to_jint(0xFFC5C6D0)
_CLR_DIVIDER_DARK = _to_jint(0xFF44474F)

_EMPTY_STATES = jarray(jarray(jint))([[]])


class _M3Palette:
    @staticmethod
    def _get_sys_color(ctx, name, fallback):
        if ctx is not None:
            try:
                if int(Build.VERSION.SDK_INT) >= 31:
                    res_id = int(ctx.getResources().getIdentifier(name, "color", "android"))
                    if res_id != 0:
                        return _to_jint(ctx.getColor(res_id))
            except Exception:
                pass
        return _to_jint(fallback)

    @classmethod
    def resolve(cls, ctx=None):
        return cls(ctx, _is_dark())

    def __init__(self, ctx, is_dark):
        self.dark = bool(is_dark)
        if self.dark:
            n900 = self._get_sys_color(ctx, "system_neutral1_900", 0xFF191C20)
            n800 = self._get_sys_color(ctx, "system_neutral1_800", 0xFF2E3135)
            n1000 = self._get_sys_color(ctx, "system_neutral1_1000", 0xFF0C0E12)
            n100 = self._get_sys_color(ctx, "system_neutral1_100", 0xFFE2E2E9)
            nv200 = self._get_sys_color(ctx, "system_neutral2_200", 0xFFC4C6D0)
            nv400 = self._get_sys_color(ctx, "system_neutral2_400", 0xFF8E9099)
            nv700 = self._get_sys_color(ctx, "system_neutral2_700", 0xFF44474F)

            self.surface = _blend_color(n900, n1000, 0.55)
            self.surface_container_low = _blend_color(n900, n1000, 0.25)
            self.surface_container = _to_jint(n900)
            self.surface_container_high = _blend_color(n900, n800, 0.45)
            self.surface_container_highest = _blend_color(n900, n800, 0.85)

            self.primary = self._get_sys_color(ctx, "system_accent1_200", 0xFFB0C6FF)
            self.on_primary = self._get_sys_color(ctx, "system_accent1_800", 0xFF002D6E)
            self.primary_container = self._get_sys_color(ctx, "system_accent1_700", 0xFF28437F)
            self.on_primary_container = self._get_sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)

            self.secondary_container = self._get_sys_color(ctx, "system_accent2_700", 0xFF3E4759)
            self.on_secondary_container = self._get_sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)

            self.on_surface = _to_jint(n100)
            self.on_surface_variant = _to_jint(nv200)
            self.outline = _to_jint(nv400)
            self.outline_variant = _to_jint(nv700)

            self.error = _to_jint(0xFFFFB4AB)
            self.error_container = _to_jint(0xFF93000A)
            self.on_error_container = _to_jint(0xFFFFDAD6)

            self.ripple = _with_alpha(n100, 0.12)
            self.ripple_primary = _with_alpha(self.primary, 0.22)
        else:
            n10 = self._get_sys_color(ctx, "system_neutral1_10", 0xFFFBFBFF)
            n50 = self._get_sys_color(ctx, "system_neutral1_50", 0xFFF0F1F8)
            n100 = self._get_sys_color(ctx, "system_neutral1_100", 0xFFE3E5EE)
            n900 = self._get_sys_color(ctx, "system_neutral1_900", 0xFF1A1B20)
            nv700 = self._get_sys_color(ctx, "system_neutral2_700", 0xFF45464F)
            nv500 = self._get_sys_color(ctx, "system_neutral2_500", 0xFF757780)
            nv200 = self._get_sys_color(ctx, "system_neutral2_200", 0xFFC5C6D0)

            self.surface = _blend_color(n10, n50, 0.25)
            self.surface_container_low = _blend_color(n10, n50, 0.55)
            self.surface_container = _to_jint(n50)
            self.surface_container_high = _blend_color(n50, n100, 0.50)
            self.surface_container_highest = _to_jint(n100)

            self.primary = self._get_sys_color(ctx, "system_accent1_600", 0xFF3E5AA9)
            self.on_primary = _to_jint(0xFFFDFBFF)
            self.primary_container = self._get_sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)
            self.on_primary_container = self._get_sys_color(ctx, "system_accent1_900", 0xFF001945)

            self.secondary_container = self._get_sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)
            self.on_secondary_container = self._get_sys_color(ctx, "system_accent2_900", 0xFF131C2B)

            self.on_surface = _to_jint(n900)
            self.on_surface_variant = _to_jint(nv700)
            self.outline = _to_jint(nv500)
            self.outline_variant = _to_jint(nv200)

            self.error = _to_jint(0xFFBA1A1A)
            self.error_container = _to_jint(0xFFFFDAD6)
            self.on_error_container = _to_jint(0xFF410002)

            self.ripple = _with_alpha(n900, 0.10)
            self.ripple_primary = _with_alpha(self.primary, 0.18)


def _m3_shape(bg_color, top_radius_dp, bottom_radius_dp=None, stroke_color=0, stroke_dp=1):
    if bottom_radius_dp is None:
        bottom_radius_dp = top_radius_dp
    t_r = float(AndroidUtilities.dp(top_radius_dp))
    b_r = float(AndroidUtilities.dp(bottom_radius_dp))
    gd = GradientDrawable()
    gd.setColor(_to_jint(bg_color))
    gd.setCornerRadii(jarray(jfloat)([t_r, t_r, t_r, t_r, b_r, b_r, b_r, b_r]))
    if stroke_color != 0:
        gd.setStroke(AndroidUtilities.dp(stroke_dp), _to_jint(stroke_color))
    return gd


def _m3_ripple(bg_color, ripple_color, top_radius_dp, bottom_radius_dp=None, stroke_color=0, stroke_dp=1):
    if bottom_radius_dp is None:
        bottom_radius_dp = top_radius_dp
    content = _m3_shape(bg_color, top_radius_dp, bottom_radius_dp, stroke_color, stroke_dp)
    mask = _m3_shape(0xFFFDFBFF, top_radius_dp, bottom_radius_dp, 0, 0)
    try:
        return RippleDrawable(_make_csl(_to_jint(ripple_color)), content, mask)
    except Exception:
        return content


def _m3_haptic(view):
    try:
        if view is not None:
            view.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
    except Exception:
        pass


def _get_nav_bar_inset(ctx):
    try:
        h = int(AndroidUtilities.navigationBarHeight)
        if h > 0:
            return h
    except Exception:
        pass
    try:
        if ctx is not None:
            res = ctx.getResources()
            rid = int(res.getIdentifier("navigation_bar_height", "dimen", "android"))
            if rid != 0:
                return int(res.getDimensionPixelSize(rid))
    except Exception:
        pass
    return 0


def _m3_button(ctx, text, bg_color, fg_color, ripple_color, stroke_color=0,
               pad_h_dp=18, pad_v_dp=10, text_size_dp=14, bold=True, on_click=None):
    dp = AndroidUtilities.dp
    btn = TextView(ctx)
    btn.setText(text)
    btn.setAllCaps(False)
    btn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, text_size_dp)
    if bold:
        btn.setTypeface(Typeface.DEFAULT_BOLD)
    btn.setTextColor(_make_csl(_to_jint(fg_color)))
    btn.setGravity(Gravity.CENTER)
    btn.setPadding(dp(pad_h_dp), dp(pad_v_dp), dp(pad_h_dp), dp(pad_v_dp))
    btn.setBackground(_m3_ripple(bg_color, ripple_color, 999, 999, stroke_color, 1))
    btn.setClickable(True)
    btn.setFocusable(True)
    try:
        btn.setElevation(0.0)
        btn.setStateListAnimator(None)
    except Exception:
        pass
    if on_click is not None:
        def _wrapped(v, _cb=on_click):
            _m3_haptic(v)
            _cb(v)
        btn.setOnClickListener(OnClickListener(_wrapped))
    return btn


def _m3_input(ctx, pal, hint="", text="", text_size_dp=15, bold=False):
    dp = AndroidUtilities.dp
    ed = EditTextBoldCursor(ctx)
    ed.setHint(hint)
    ed.setTextSize(TypedValue.COMPLEX_UNIT_DIP, text_size_dp)
    if bold:
        ed.setTypeface(Typeface.DEFAULT_BOLD)
    ed.setTextColor(_make_csl(pal.on_surface))
    _safe_set_hint_color(ed, _make_csl(pal.on_surface_variant))
    try:
        ed.setCursorColor(pal.primary)
    except Exception:
        pass
    ed.setSingleLine(True)
    ed.setBackground(_m3_shape(pal.surface_container_low, 12, 12, pal.outline_variant, 1))
    ed.setPadding(dp(14), dp(11), dp(14), dp(11))
    try:
        ed.setElevation(0.0)
    except Exception:
        pass
    if text:
        ed.setText(text)
    return ed


def _m3_drag_handle(ctx, pal):
    dp = AndroidUtilities.dp
    handle = View(ctx)
    handle.setBackground(_m3_shape(pal.outline_variant, 999, 999))
    lp = LinearLayout.LayoutParams(dp(36), dp(4))
    lp.gravity = Gravity.CENTER_HORIZONTAL
    lp.topMargin = dp(10)
    lp.bottomMargin = dp(12)
    handle.setLayoutParams(lp)
    return handle


def _m3_checkbox(ctx, pal, is_done, size_dp=22, stroke_color=None):
    dp = AndroidUtilities.dp
    cs = dp(size_dp)
    frame = FrameLayout(ctx)
    cview = View(ctx)
    chk = TextView(ctx)
    chk.setText("✓")
    chk.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12)
    chk.setTypeface(Typeface.DEFAULT_BOLD)
    chk.setGravity(Gravity.CENTER)
    frame.addView(cview, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    frame.addView(chk, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    _style_m3_checkbox(cview, chk, pal, is_done, stroke_color=stroke_color)
    return frame, cview, chk, cs


def _style_m3_checkbox(cview, chk, pal, is_done, stroke_color=None):
    dp = AndroidUtilities.dp
    bg = GradientDrawable()
    bg.setShape(GradientDrawable.OVAL)
    if is_done:
        bg.setColor(_to_jint(pal.primary))
        chk.setTextColor(_make_csl(pal.on_primary))
        chk.setVisibility(View.VISIBLE)
    else:
        bg.setColor(_to_jint(0x00000000))
        bg.setStroke(dp(2), _to_jint(stroke_color if stroke_color is not None else pal.outline))
        chk.setVisibility(View.GONE)
    cview.setBackground(bg)


def _create_m3_sheet_dialog(ctx, content_view, cancel_on_touch_outside=False):
    dlg = Dialog(ctx)
    dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
    dlg.setCanceledOnTouchOutside(cancel_on_touch_outside)
    wrapper = FrameLayout(ctx)
    wrapper.addView(content_view, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    dlg.setContentView(wrapper)
    win = dlg.getWindow()
    if win is not None:
        win.setBackgroundDrawable(ColorDrawable(0))
        win.setGravity(Gravity.BOTTOM)
        win.setLayout(MATCH_PARENT, WRAP_CONTENT)
        try:
            win.clearFlags(
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                | WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM
            )
            win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        except Exception:
            pass
    return dlg


def _create_m3_center_dialog(ctx, content_view, cancel_on_touch_outside=True):
    dp = AndroidUtilities.dp
    dlg = Dialog(ctx)
    dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
    dlg.setCanceledOnTouchOutside(cancel_on_touch_outside)
    outer = FrameLayout(ctx)
    outer.setPadding(dp(20), dp(20), dp(20), dp(20))
    outer.addView(content_view, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    dlg.setContentView(outer)
    win = dlg.getWindow()
    if win is not None:
        win.setBackgroundDrawable(ColorDrawable(0))
        win.setGravity(Gravity.CENTER)
        win.setLayout(MATCH_PARENT, WRAP_CONTENT)
    return dlg

_STRINGS = {
    "header_loc": {
        "en": "Localization",
        "ru": "Локализация",
    },
    "lang_select": {
        "en": "Language",
        "ru": "Язык",
    },
    "header_info": {
        "en": "Information",
        "ru": "Информация",
    },
    "info_channel": {
        "en": "Channel",
        "ru": "Канал",
    },
    "info_doc": {
        "en": "Documentation",
        "ru": "Документация",
    },
    "header_custom": {
        "en": "Customization",
        "ru": "Кастомизация",
    },
    "done_emoji_title": {
        "en": "Done emoji",
        "ru": "Эмодзи выполнено",
    },
    "done_emoji_sub": {
        "en": "Emoji for completed tasks (default: {def_emoji})",
        "ru": "Эмодзи для выполненных задач (по умолчанию: {def_emoji})",
    },
    "pending_emoji_title": {
        "en": "Pending emoji",
        "ru": "Эмодзи в ожидании",
    },
    "pending_emoji_sub": {
        "en": "Symbol for pending tasks (default: {def_emoji})",
        "ru": "Символ для ожидающих задач (по умолчанию: {def_emoji})",
    },
    "menu_todo_list": {
        "en": "Todo List",
        "ru": "Список задач",
    },
    "completed_count": {
        "en": "{done}/{total} completed",
        "ru": "{done}/{total} выполнено",
    },
    "edit_btn": {
        "en": "Edit",
        "ru": "Изменить",
    },
    "only_author_toggle": {
        "en": "Only author can toggle tasks",
        "ru": "Только автор может отмечать задачи",
    },
    "only_author_edit": {
        "en": "Can only edit your own lists",
        "ru": "Редактировать можно только свои списки",
    },
    "save_btn": {
        "en": "Save",
        "ru": "Сохранить",
    },
    "edit_neutral_btn": {
        "en": "✏️ Edit",
        "ru": "✏️ Изменить",
    },
    "edit_todo_title": {
        "en": "✏️ Edit Todo",
        "ru": "✏️ Редактирование списка",
    },
    "list_title_hint": {
        "en": "List title",
        "ru": "Название списка",
    },
    "subtitle_hint": {
        "en": "Subtitle (optional)",
        "ru": "Подзаголовок (необязательно)",
    },
    "max_tasks_err": {
        "en": "Maximum {max} tasks",
        "ru": "Максимум {max} задач",
    },
    "task_hint": {
        "en": "Task {num}",
        "ru": "Задача {num}",
    },
    "add_task_btn": {
        "en": "＋ Add task",
        "ru": "＋ Добавить задачу",
    },
    "enter_title_err": {
        "en": "Enter a title",
        "ru": "Введите название",
    },
    "new_todo_title": {
        "en": "New Todo List",
        "ru": "Новый список задач",
    },
    "title_long_err": {
        "en": "Title too long",
        "ru": "Название слишком длинное",
    },
    "add_one_task_err": {
        "en": "Add at least one task",
        "ru": "Добавьте хотя бы одну задачу",
    },
    "send_btn": {
        "en": "Send",
        "ru": "Отправить",
    },
}


def _app_version():
    try:
        return str(BuildVars.BUILD_VERSION_STRING).strip()
    except Exception:
        return ""


def _render_disabled():
    v = _app_version()
    if not v:
        return False
    parts = v.split(".")
    try:
        nums = tuple(int(x) for x in parts[:3])
    except Exception:
        return v.startswith("12.5.1")
    return nums == (12, 5, 1)


def _get_lang(plugin=None):
    ref = plugin or _plugin_ref
    if ref:
        try:
            val = ref.get_setting("lang", 0)
            if val == 1 or str(val) == "1" or str(val).lower() in ("ru", "русский"):
                return "ru"
        except Exception:
            pass
    return "en"


def _L(key, plugin=None, **kwargs):
    lang = _get_lang(plugin)
    st = _STRINGS.get(key, {})
    res = st.get(lang, st.get("en", key))
    if kwargs:
        try:
            return res.format(**kwargs)
        except Exception:
            return res
    return res


def _make_csl(color):
    return ColorStateList(_EMPTY_STATES, jarray(jint)([color]))


def _is_dark():
    try:
        return Theme.isCurrentThemeDark()
    except Exception:
        return False


def _csl(key):
    try:
        return _make_csl(Theme.getColor(key))
    except Exception:
        if _is_dark():
            return _make_csl(_CLR_WHITE)
        return _make_csl(_CLR_BLACK)


def _fg():
    return _csl(Theme.key_dialogTextBlack)


def _fg_hint():
    try:
        c = Theme.getColor(Theme.key_dialogTextHint)
        if c is not None and c != 0:
            return _make_csl(c)
        c = Theme.getColor(Theme.key_dialogTextGray2)
        if c is not None and c != 0:
            return _make_csl(c)
    except Exception:
        pass
    return _make_csl(_CLR_GRAY)


def _fg_blue():
    return _csl(Theme.key_dialogTextBlue2)


def _safe_set_hint_color(view, csl):
    try:
        view.setHintTextColor(csl)
    except Exception:
        pass


def _divider():
    return _CLR_DIVIDER_DARK if _is_dark() else _CLR_DIVIDER_LIGHT


def _done_emoji():
    if _plugin_ref:
        v = _plugin_ref.get_setting("emoji_done", DEFAULT_DONE)
        if v:
            return v
    return DEFAULT_DONE


def _pending_emoji():
    if _plugin_ref:
        v = _plugin_ref.get_setting("emoji_pending", DEFAULT_PENDING)
        if v:
            return v
    return DEFAULT_PENDING


def _u16len(s):
    return len(s.encode("utf-16-le")) // 2


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_html(title, subtitle, tasks, done=None):
    if done is None:
        done = []
    de = _done_emoji()
    pe = _pending_emoji()
    p = ["<b>" + TODO_PREFIX + " " + _esc(title) + "</b>"]
    if subtitle:
        p.append("<i>" + _esc(subtitle) + "</i>")
    p.append(TODO_SEP)
    for i, t in enumerate(tasks):
        tid = i + 1
        tx = _esc(t)
        if tid in done:
            p.append("[" + de + "] <s>" + tx + "</s>")
        else:
            p.append("[" + pe + "] " + tx)
    return "\n".join(p)


def _strip_s_tags(text):
    s = text.strip()
    if s.startswith("<s>") and s.endswith("</s>"):
        return s[3:-4], True
    return s, False


def _parse_bracketed_marker(line):
    s = line.strip()
    if not s.startswith("["):
        return None, s
    close = s.find("]")
    if close == -1:
        return None, s
    marker = s[1:close]
    rest = s[close + 1:].strip()
    return marker, rest


def parse_todo(text):
    if not text or not isinstance(text, str):
        return None
    ls = text.strip().split("\n")
    if len(ls) < 3:
        return None
    if not ls[0].startswith(TODO_PREFIX):
        return None
    title = ls[0][len(TODO_PREFIX):].strip()
    sub = ""
    ts = -1
    if ls[1] == TODO_SEP:
        ts = 2
    elif len(ls) >= 4 and ls[2] == TODO_SEP:
        sub = ls[1]
        ts = 3
    else:
        return None
    if ts >= len(ls):
        return None
    de = _done_emoji()
    pe = _pending_emoji()
    known_done = {de, DEFAULT_DONE, "✅"}
    known_pending = {pe, DEFAULT_PENDING, "⏳", "⠀", "🔄"}
    tasks = []
    done = []
    for l in ls[ts:]:
        stripped = l.strip()
        if not stripped:
            continue
        tid = len(tasks) + 1
        marker, rest = _parse_bracketed_marker(stripped)
        if marker is not None:
            clean_task, had_s = _strip_s_tags(rest)
            if had_s or marker in known_done:
                done.append(tid)
            tasks.append(clean_task)
            continue
        matched = False
        for d in sorted(known_done, key=len, reverse=True):
            if stripped.startswith(d):
                raw_task = stripped[len(d):].strip()
                clean_task, had_s = _strip_s_tags(raw_task)
                done.append(tid)
                tasks.append(clean_task)
                matched = True
                break
        if not matched:
            for pend in sorted(known_pending, key=len, reverse=True):
                if stripped.startswith(pend):
                    tasks.append(stripped[len(pend):].strip())
                    matched = True
                    break
        if not matched:
            clean_task, had_s = _strip_s_tags(stripped)
            if had_s:
                done.append(tid)
            tasks.append(clean_task)
    if not tasks:
        return None
    return {"title": title, "sub": sub, "tasks": tasks, "done": done}


def _cell_id(cell):
    try:
        return int(System.identityHashCode(cell))
    except Exception:
        return id(cell)


def _cache_put(cache, key, value):
    if key in cache:
        cache.move_to_end(key)
    cache[key] = value
    while len(cache) > _MAX_CACHE_ENTRIES:
        cache.popitem(last=False)


def _get_msg_key(mo):
    try:
        acc = getattr(mo, "currentAccount", None)
        if acc is None:
            from org.telegram.messenger import UserConfig
            acc = int(UserConfig.selectedAccount)
        else:
            acc = int(acc)
        mid = int(mo.getId())
        did = int(mo.getDialogId())
        return (acc, did, mid)
    except Exception:
        return None


def _make_card_tag(key, raw):
    return CARD_TAG_PREFIX + str(key[0]) + ":" + str(key[1]) + ":" + str(key[2]) + ":" + str(hash(raw))


def _find_card(cell):
    try:
        for i in range(cell.getChildCount()):
            child = cell.getChildAt(i)
            if child is not None:
                try:
                    tag = child.getTag()
                    if tag is not None and str(tag).startswith(CARD_TAG_PREFIX):
                        return child
                except Exception:
                    pass
    except Exception:
        pass
    return None


def _find_card_tag(cell):
    try:
        for i in range(cell.getChildCount()):
            child = cell.getChildAt(i)
            if child is not None:
                try:
                    tag = child.getTag()
                    if tag is not None and str(tag).startswith(CARD_TAG_PREFIX):
                        return str(tag)
                except Exception:
                    pass
    except Exception:
        pass
    return None


def _remove_card(cell):
    try:
        cid = _cell_id(cell)
        _active_todo_cells.discard(cid)
        _attached_cell_refs.pop(cid, None)
        _cell_height_state.pop(cid, None)
    except Exception:
        pass
    try:
        for i in range(cell.getChildCount() - 1, -1, -1):
            child = cell.getChildAt(i)
            if child is not None:
                try:
                    tag = child.getTag()
                    if tag is not None and str(tag).startswith(CARD_TAG_PREFIX):
                        cell.removeViewAt(i)
                except Exception:
                    pass
    except Exception:
        pass


def _get_mo_from_cell(cell):
    try:
        mo = cell.getMessageObject()
        if mo is not None:
            return mo
    except Exception:
        pass
    try:
        mo = get_private_field(cell, "currentMessageObject")
        if mo is not None:
            return mo
    except Exception:
        pass
    return None


def _build_card(ctx, parsed, mo, key, card_tag):
    dp = AndroidUtilities.dp
    pal = _M3Palette.resolve(ctx)
    is_out = mo.isOut()
    try:
        text_color_int = _to_jint(Theme.getColor(Theme.key_chat_messageTextOut if is_out else Theme.key_chat_messageTextIn))
    except Exception:
        text_color_int = pal.on_surface
    text_color = _make_csl(text_color_int)
    muted_text_color = _make_csl(_with_alpha(text_color_int, 0.72))
    done_text_color = _make_csl(_with_alpha(text_color_int, 0.56))
    divider_color = _with_alpha(text_color_int, 0.14)
    row_ripple = _with_alpha(text_color_int, 0.10)
    pending_stroke = _with_alpha(text_color_int, 0.42)

    done_count = len(parsed["done"])
    total_count = len(parsed["tasks"])

    card = LinearLayout(ctx)
    card.setOrientation(LinearLayout.VERTICAL)
    card.setTag(card_tag)
    card.setPadding(dp(4), dp(2), dp(8), 0)

    header_row = LinearLayout(ctx)
    header_row.setOrientation(LinearLayout.HORIZONTAL)
    header_row.setGravity(Gravity.CENTER_VERTICAL)

    title_tv = TextView(ctx)
    title_tv.setText(parsed["title"])
    title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5)
    title_tv.setTypeface(Typeface.DEFAULT_BOLD)
    title_tv.setTextColor(text_color)
    header_row.addView(title_tv, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0))

    badge_tv = TextView(ctx)
    badge_tv.setText(str(done_count) + "/" + str(total_count))
    badge_tv.setAllCaps(False)
    badge_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5)
    badge_tv.setTypeface(Typeface.DEFAULT_BOLD)
    badge_tv.setTextColor(_make_csl(pal.on_primary_container))
    badge_tv.setPadding(dp(9), dp(3), dp(9), dp(3))
    badge_tv.setBackground(_m3_shape(pal.primary_container, 999, 999))
    try:
        badge_tv.setElevation(0.0)
    except Exception:
        pass
    blp = LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT)
    blp.setMargins(dp(8), 0, 0, 0)
    header_row.addView(badge_tv, blp)
    card.addView(header_row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 2))

    if parsed["sub"]:
        sub_tv = TextView(ctx)
        sub_tv.setText(parsed["sub"])
        sub_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
        sub_tv.setTypeface(None, Typeface.ITALIC)
        sub_tv.setTextColor(muted_text_color)
        card.addView(sub_tv, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 1, 0, 2))

    prog_track = LinearLayout(ctx)
    prog_track.setOrientation(LinearLayout.HORIZONTAL)
    prog_track.setBackground(_m3_shape(divider_color, 999, 999))
    if total_count > 0:
        if done_count > 0:
            prog_fill = View(ctx)
            prog_fill.setBackground(_m3_shape(pal.primary, 999, 999))
            prog_track.addView(prog_fill, LinearLayout.LayoutParams(0, MATCH_PARENT, float(done_count)))
        rem = total_count - done_count
        if rem > 0:
            prog_rem = View(ctx)
            prog_track.addView(prog_rem, LinearLayout.LayoutParams(0, MATCH_PARENT, float(rem)))
    card.addView(prog_track, LayoutHelper.createLinear(MATCH_PARENT, 4, 0, 7, 0, 7))

    done_set = set(parsed["done"])
    for i, task in enumerate(parsed["tasks"]):
        tid = i + 1
        is_done = tid in done_set

        row = LinearLayout(ctx)
        row.setOrientation(LinearLayout.HORIZONTAL)
        row.setGravity(Gravity.CENTER_VERTICAL)
        row.setPadding(dp(4), dp(6), dp(4), dp(6))
        row.setBackground(_m3_ripple(0x00000000, row_ripple, 12, 12))
        try:
            row.setElevation(0.0)
        except Exception:
            pass

        frame, _cview, _chk, cs = _m3_checkbox(ctx, pal, is_done, size_dp=20, stroke_color=pending_stroke)
        clp = LinearLayout.LayoutParams(cs, cs)
        clp.setMargins(0, 0, dp(12), 0)
        frame.setLayoutParams(clp)
        row.addView(frame)

        task_tv = TextView(ctx)
        task_tv.setText(task)
        task_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
        if is_done:
            task_tv.setPaintFlags(task_tv.getPaintFlags() | 0x10)
            task_tv.setTextColor(done_text_color)
        else:
            task_tv.setTextColor(text_color)
        tlp = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0)
        task_tv.setLayoutParams(tlp)
        row.addView(task_tv)

        def on_row_click(v, _key=key, _tid=tid):
            _m3_haptic(v)
            if not _plugin_ref:
                return
            data = _msg_data_cache.get(_key)
            if not data:
                return
            m_ref = data.get("mo_ref")
            m = m_ref.get() if m_ref is not None else None
            if m is None:
                return
            if not m.isOut():
                BulletinHelper.show_error(_L("only_author_toggle"))
                return
            _plugin_ref._toggle_task_by_key(_key, _tid)

        row.setOnClickListener(OnClickListener(on_row_click))
        row.setClickable(True)
        card.addView(row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

    sep2 = View(ctx)
    sep2.setBackgroundColor(divider_color)
    card.addView(sep2, LayoutHelper.createLinear(MATCH_PARENT, 1, 0, 5, 0, 6))

    footer_row = LinearLayout(ctx)
    footer_row.setOrientation(LinearLayout.VERTICAL)
    footer_row.setPadding(0, dp(2), 0, dp(14) if not mo.isOut() else 0)

    footer = TextView(ctx)
    footer.setText(_L("completed_count", done=done_count, total=total_count))
    footer.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5)
    footer.setTextColor(muted_text_color)
    footer_row.addView(footer, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

    if mo.isOut():
        edit_wrap = LinearLayout(ctx)
        edit_wrap.setOrientation(LinearLayout.HORIZONTAL)
        edit_wrap.setGravity(Gravity.CENTER)
        edit_wrap.setPadding(0, dp(8), 0, dp(14))

        def on_edit_click(v, _key=key):
            if not _plugin_ref:
                return
            data = _msg_data_cache.get(_key)
            if not data:
                return
            m_ref = data.get("mo_ref")
            _mo = m_ref.get() if m_ref is not None else None
            _parsed = data.get("parsed")
            if not _mo or not _parsed:
                return
            try:
                from client_utils import get_last_fragment
                frag = get_last_fragment()
                if frag:
                    run_on_ui_thread(lambda: _plugin_ref._show_toggle(frag, _mo, _parsed))
            except Exception as e:
                log("TodoList edit btn: " + str(e))

        edit_btn = _m3_button(
            ctx,
            _L("edit_btn"),
            pal.secondary_container,
            pal.on_secondary_container,
            pal.ripple,
            pad_h_dp=18,
            pad_v_dp=6,
            text_size_dp=13,
            bold=True,
            on_click=on_edit_click,
        )
        edit_wrap.addView(edit_btn, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))
        footer_row.addView(edit_wrap, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

    card.addView(footer_row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

    return card


def _calc_position(cell, mo):
    dp = AndroidUtilities.dp
    tx = dp(12)
    ty = dp(10)
    card_w = dp(260)
    bg_left = 0
    bw = 0
    cell_w = 0

    try:
        cell_w = int(cell.getMeasuredWidth())
        if cell_w <= 0:
            cell_w = int(cell.getWidth())
    except Exception:
        cell_w = 0

    try:
        ty = int(cell.textY)
    except Exception:
        try:
            v = get_private_field(cell, "textY")
            if v is not None:
                ty = int(v)
        except Exception:
            pass

    try:
        bw = int(cell.backgroundWidth)
    except Exception:
        try:
            v = get_private_field(cell, "backgroundWidth")
            if v is not None:
                bw = int(v)
        except Exception:
            pass

    try:
        v = get_private_field(cell, "backgroundDrawableLeft")
        if v is not None:
            bg_left = int(v)
        elif cell_w > 0 and mo.isOut():
            bg_left = cell_w - bw
    except Exception:
        if cell_w > 0 and mo.isOut():
            bg_left = cell_w - bw
        else:
            bg_left = 0

    if bw > 0:
        tx = bg_left + dp(10)
        card_w = bw - dp(20)
    if cell_w > 0:
        if tx < dp(4):
            tx = dp(4)
        max_w = cell_w - tx - dp(4)
        if max_w > 0:
            card_w = min(card_w, max_w)
    if card_w < dp(140):
        card_w = dp(140)

    return tx, ty, card_w


def _fix_total_height(cell, mo, ch, key=None):
    try:
        if ch <= 0:
            return
        if key is None:
            key = _get_msg_key(mo)
        text_h = 0
        try:
            text_h = int(mo.textHeight())
        except Exception:
            pass

        current_total = 0
        try:
            current_total = int(cell.totalHeight)
        except Exception:
            try:
                v = get_private_field(cell, "totalHeight")
                if v is None:
                    return
                current_total = int(v)
            except Exception:
                return

        if current_total <= 0:
            return

        cell_id = _cell_id(cell)

        last_state = _cell_height_state.get(cell_id)
        if last_state and last_state.get("key") == key and last_state.get("modified_total_height") == current_total and last_state.get("ch") == ch:
            return

        new_total = current_total - text_h + ch
        if new_total > 0:
            try:
                cell.totalHeight = new_total
            except Exception:
                try:
                    set_private_field(cell, "totalHeight", new_total)
                except Exception:
                    pass
            _cell_height_state[cell_id] = {
                "key": key,
                "base_total_height": current_total,
                "modified_total_height": new_total,
                "ch": ch,
                "text_h": text_h
            }
    except Exception as e:
        log("TodoList fix_total_height: " + str(e))


def _build_topic_reply(peer_id, topic_id):
    if not topic_id or topic_id <= 1:
        return None
    try:
        from org.telegram.messenger import MessageObject, UserConfig
        chat_id = int(-peer_id)
        topic = get_messages_controller().getTopicsController().findTopic(chat_id, int(topic_id))
        if topic is None or topic.topicStartMessage is None:
            return None
        obj = MessageObject(int(UserConfig.selectedAccount), topic.topicStartMessage, False, False)
        if obj.messageOwner is None:
            return None
        _ = obj.getId()
        obj.isTopicMainMessage = True
        return obj
    except Exception:
        return None



# ============================================================
# MaxExteraPlugins Shared Author & Channel Subscription Module
# ============================================================
class AuthorChannelHelper:
    CONFIG_URL = "https://raw.githubusercontent.com/MaxExteraPlugins/config/main/links.json"
    GLOBAL_PREFS_NAME = "max_extera_plugins_global"
    HINT_TAG = "mep_sub_hint_cell"

    DEFAULT_LINKS = {
        "channel_username": "MaxExteraPlugins",
        "channel_url": "https://t.me/MaxExteraPlugins",
        "header": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "buttons": [
            {"title": {"ru": "Канал автора", "en": "Author's Channel"}, "icon": "msg_channel", "url": "https://t.me/MaxExteraPlugins"},
            {"title": {"ru": "Сообщить о баге", "en": "Report a bug"}, "icon": "msg_help", "url": "https://t.me/MaxExteraBot"}
        ]
    }

    _TEXTS = {
        "hint_title": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "hint_subtitle": {
            "ru": "Вы используете наши плагины — будем рады подписке!",
            "en": "You use our plugins — we'd appreciate your subscription!"
        },
        "settings_channel": {"ru": "Канал автора", "en": "Author's Channel"},
        "settings_bug_report": {"ru": "Сообщить о баге", "en": "Report a bug"}
    }

    @classmethod
    def is_ru(cls) -> bool:
        try:
            from org.telegram.messenger import LocaleController
            lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
            return lang in ("ru", "be", "uk", "kk")
        except Exception:
            return True

    @classmethod
    def tr(cls, key: str) -> str:
        entry = cls._TEXTS.get(key, {})
        return entry.get("ru" if cls.is_ru() else "en", entry.get("en", key))

    def __init__(self, plugin, icon_sticker=None):
        self.plugin = plugin
        self.icon_sticker = icon_sticker or getattr(plugin, "__icon__", "MaxExteraPluginsStickers/1")
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._dialogs_hooks = []

    def _get_global_prefs(self):
        try:
            from org.telegram.messenger import ApplicationLoader
            ctx = ApplicationLoader.applicationContext
            if ctx is not None:
                return ctx.getSharedPreferences(self.GLOBAL_PREFS_NAME, 0)
        except Exception:
            pass
        return None

    def _get_g_bool(self, key: str, default: bool = False) -> bool:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return bool(prefs.getBoolean(key, default))
        except Exception:
            pass
        return default

    def _set_g_bool(self, key: str, val: bool):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putBoolean(key, bool(val)).apply()
        except Exception:
            pass

    def _get_g_long(self, key: str, default: int = 0) -> int:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return int(prefs.getLong(key, int(default)))
        except Exception:
            pass
        return int(default)

    def _set_g_long(self, key: str, val: int):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putLong(key, int(val)).apply()
        except Exception:
            pass

    def _get_g_str(self, key: str, default=None):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return prefs.getString(key, default)
        except Exception:
            pass
        return default

    def _set_g_str(self, key: str, val: str):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putString(key, str(val)).apply()
        except Exception:
            pass

    def _is_globally_dismissed(self) -> bool:
        if self._get_g_bool("sub_card_dismissed", False):
            return True
        try:
            if bool(self.plugin.get_setting("never_show_sub_prompt", False)):
                self._set_g_bool("sub_card_dismissed", True)
                return True
        except Exception:
            pass
        return False

    def _is_globally_subscribed(self) -> bool:
        if self._get_g_bool("sub_was_subscribed", False):
            return True
        try:
            if bool(self.plugin.get_setting("was_subscribed", False)):
                self._set_g_bool("sub_was_subscribed", True)
                return True
        except Exception:
            pass
        return False

    def on_load(self):
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._load_remote_links_async()
        if not self._is_globally_dismissed() and not self._is_globally_subscribed():
            self._install_dialogs_hooks()
            self._check_initial_subscription_flow()

    def on_event(self, event_type):
        try:
            if self._stopped or not self._recheck_on_resume:
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._recheck_on_resume = False
                self._hide_hint_now()
                return
            name = str(event_type).upper()
            if name.endswith("START") or name.endswith("RESUME"):
                self._recheck_on_resume = False
                def _bg_check():
                    try:
                        if self._stopped:
                            return
                        if self.is_subscribed():
                            self._set_g_bool("sub_was_subscribed", True)
                            try:
                                self.plugin.set_setting("was_subscribed", True)
                            except Exception:
                                pass
                            self._not_sub_verified = False
                            self._hide_hint_now()
                    except Exception:
                        pass
                from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
                run_on_queue(_bg_check, EXTERNAL_NETWORK_QUEUE)
        except Exception:
            pass

    def on_unload(self):
        self._stopped = True
        self._unhook_dialogs()

    def is_allowed(self) -> bool:
        return True

    def _get_links(self) -> dict:
        import json
        raw = self._get_g_str("remote_links_cache", None)
        if not raw:
            raw = self.plugin.get_setting("remote_links_cache", None)
        if raw:
            try:
                data = json.loads(str(raw))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return self.DEFAULT_LINKS

    def _load_remote_links_async(self):
        def worker():
            try:
                if self._stopped:
                    return
                import time, urllib.request, json
                now = int(time.time())
                last_ts = self._get_g_long("remote_links_cache_ts", 0)
                if not last_ts:
                    last_ts = int(self.plugin.get_setting("remote_links_cache_ts", 0) or 0)
                cached = self._get_g_str("remote_links_cache", None) or self.plugin.get_setting("remote_links_cache", None)
                if now - last_ts < 21600 and cached:
                    cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)
                    if not cid:
                        links = self._get_links()
                        self._resolve_channel_in_telegram(links.get("channel_username", "MaxExteraPlugins"))
                    return
                req = urllib.request.Request(self.CONFIG_URL, headers={"User-Agent": "MaxExteraPlugins"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200 and not self._stopped:
                        data = json.loads(resp.read().decode("utf-8"))
                        if isinstance(data, dict):
                            raw_str = json.dumps(data)
                            self._set_g_str("remote_links_cache", raw_str)
                            self._set_g_long("remote_links_cache_ts", now)
                            try:
                                self.plugin.set_setting("remote_links_cache", raw_str)
                                self.plugin.set_setting("remote_links_cache_ts", now)
                            except Exception:
                                pass
                            self._resolve_channel_in_telegram(data.get("channel_username", "MaxExteraPlugins"))
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(worker, EXTERNAL_NETWORK_QUEUE)

    def _open_url(self, url: str, view=None):
        try:
            from org.telegram.messenger.browser import Browser
            from org.telegram.messenger import ApplicationLoader
            from client_utils import get_last_fragment
            ctx = None
            if view is not None:
                ctx = view.getContext()
            if ctx is None:
                frag = get_last_fragment()
                if frag is not None:
                    ctx = frag.getParentActivity()
            if ctx is None:
                ctx = ApplicationLoader.applicationContext
            Browser.openUrl(ctx, url)
        except Exception:
            pass

    def _resolve_channel_in_telegram(self, username: str):
        try:
            from org.telegram.messenger import UserConfig, MessagesController
            from org.telegram.tgnet import TLRPC, ConnectionsManager
            from client_utils import RequestCallback
            clean_user = str(username or "").lstrip("@")
            if not clean_user:
                return
            acc = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(acc)
            if not mc:
                return
            req = TLRPC.TL_contacts_resolveUsername()
            req.username = clean_user
            helper_ref = self
            def _on_resolved(response, error):
                try:
                    if helper_ref._stopped or error is not None or response is None:
                        return
                    chats = getattr(response, "chats", None)
                    if chats is not None and chats.size() > 0:
                        try:
                            MessagesController.getInstance(acc).putChats(chats, False)
                        except Exception:
                            pass
                        c = chats.get(0)
                        cid = int(getattr(c, "id", 0) or 0)
                        if cid > 0:
                            helper_ref._set_g_long("resolved_channel_id", cid)
                            try:
                                helper_ref.plugin.set_setting("resolved_channel_id", cid)
                            except Exception:
                                pass
                except Exception:
                    pass
            ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(_on_resolved, acc))
        except Exception:
            pass

    def is_subscribed(self) -> bool:
        try:
            from org.telegram.messenger import UserConfig, MessagesController, MessagesStorage
            from java.lang import Long as JLong
            links = self._get_links()
            target = str(links.get("channel_username", "MaxExteraPlugins") or "MaxExteraPlugins").lower().lstrip("@")
            saved_cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)

            for acc in range(UserConfig.MAX_ACCOUNT_COUNT):
                try:
                    uconf = UserConfig.getInstance(acc)
                    if not uconf.isClientActivated():
                        continue

                    mc = MessagesController.getInstance(acc)
                    storage = MessagesStorage.getInstance(acc)

                    # 1. In-memory check by resolved_channel_id
                    if saved_cid and mc is not None:
                        try:
                            c = mc.getChat(JLong(saved_cid))
                            if c is not None:
                                left = bool(getattr(c, "left", True))
                                kicked = bool(getattr(c, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 2. In-memory check by username
                    if mc is not None:
                        try:
                            chat = mc.getUserOrChat(target)
                            if chat is not None:
                                cid = int(getattr(chat, "id", 0) or 0)
                                if cid and not saved_cid:
                                    saved_cid = cid
                                    self._set_g_long("resolved_channel_id", cid)
                                    try:
                                        self.plugin.set_setting("resolved_channel_id", cid)
                                    except Exception:
                                        pass
                                left = bool(getattr(chat, "left", True))
                                kicked = bool(getattr(chat, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 3. In-memory dialogs check
                    if mc is not None:
                        try:
                            dialog_lists = []
                            d_chan = getattr(mc, "dialogsChannelsOnly", None)
                            if d_chan is not None and d_chan.size() > 0:
                                dialog_lists.append(d_chan)
                            d_all = mc.getAllDialogs() if hasattr(mc, "getAllDialogs") else getattr(mc, "allDialogs", None)
                            if d_all is not None and d_all.size() > 0:
                                dialog_lists.append(d_all)

                            for d_list in dialog_lists:
                                limit = min(d_list.size(), 300)
                                for i in range(limit):
                                    d = d_list.get(i)
                                    did = getattr(d, "id", 0)
                                    if did < 0:
                                        cid = -did
                                        if saved_cid and cid == saved_cid:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                left = bool(getattr(c, "left", True))
                                                kicked = bool(getattr(c, "kicked", False))
                                                if not left and not kicked:
                                                    return True
                                        else:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                uname = str(getattr(c, "username", "") or "").lower()
                                                if uname == target:
                                                    if not saved_cid:
                                                        saved_cid = cid
                                                        self._set_g_long("resolved_channel_id", cid)
                                                        try:
                                                            self.plugin.set_setting("resolved_channel_id", cid)
                                                        except Exception:
                                                            pass
                                                    left = bool(getattr(c, "left", True))
                                                    kicked = bool(getattr(c, "kicked", False))
                                                    if not left and not kicked:
                                                        return True
                        except Exception:
                            pass

                    # 4. Storage check (SQLite on disk)
                    if storage is not None and saved_cid:
                        try:
                            if storage.containsLocalDialog(JLong(-saved_cid)):
                                c_sync = storage.getChatSync(JLong(saved_cid))
                                if c_sync is not None:
                                    left = bool(getattr(c_sync, "left", True))
                                    kicked = bool(getattr(c_sync, "kicked", False))
                                    if not left and not kicked:
                                        return True
                                else:
                                    return True
                        except Exception:
                            pass

                        try:
                            db = storage.getDatabase()
                            if db is not None:
                                cur = db.queryFinalized("SELECT did FROM dialogs WHERE did = ?", [JLong(-saved_cid)])
                                if cur is not None:
                                    has_row = bool(cur.next())
                                    cur.dispose()
                                    if has_row:
                                        return True
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _build_author_items(self):
        from ui.settings import Header, Text
        links = self._get_links()
        buttons_config = links.get("buttons")

        author_items = []
        if isinstance(buttons_config, list):
            for btn in buttons_config:
                if not isinstance(btn, dict):
                    continue
                raw_url = btn.get("url")
                if isinstance(raw_url, dict):
                    keys = [
                        getattr(self.plugin, "id", None),
                        globals().get("__id__", None),
                        globals().get("__name__", None),
                        self.plugin.__class__.__name__
                    ]
                    keys += [k.lower() for k in keys if isinstance(k, str)]
                    resolved_url = ""
                    for k in keys:
                        if k and k in raw_url:
                            resolved_url = str(raw_url[k] or "").strip()
                            if resolved_url:
                                break
                    url = resolved_url
                elif isinstance(raw_url, str):
                    url = raw_url.strip()
                else:
                    url = ""

                if not url:
                    continue

                title_data = btn.get("title")
                if isinstance(title_data, dict):
                    title = title_data.get("ru" if self.is_ru() else "en") or title_data.get("en") or title_data.get("ru") or ""
                elif isinstance(title_data, str) and title_data:
                    title = title_data
                else:
                    title = btn.get("title_ru" if self.is_ru() else "title_en") or btn.get("title_ru") or btn.get("title_en") or ""

                if not title:
                    continue
                icon = str(btn.get("icon") or "msg_channel").strip()

                def make_click(u):
                    return lambda v=None: self._open_url(u, v)

                author_items.append(Text(text=title, icon=icon, on_click=make_click(url)))
        else:
            for k, text_key, icon_name in [
                ("channel_url", "settings_channel", "msg_channel"),
                ("bug_report_url", "settings_bug_report", "msg_help")
            ]:
                u = str(links.get(k) or "").strip()
                if u:
                    author_items.append(Text(text=self.tr(text_key), icon=icon_name, on_click=lambda v=None, target_u=u: self._open_url(target_u, v)))

        hdr = links.get("header") or "MaxExteraPlugins"
        if isinstance(hdr, dict):
            hdr_text = hdr.get("ru" if self.is_ru() else "en") or hdr.get("ru") or hdr.get("en") or "MaxExteraPlugins"
        else:
            hdr_text = str(hdr)
        return hdr_text, author_items

    def append_settings(self, original_items=None) -> list:
        from ui.settings import Header, Divider

        if original_items and any(getattr(x, "text", "") == "MaxExteraPlugins" for x in original_items if type(x).__name__ == "Header"):
            return original_items

        hdr_text, author_items = self._build_author_items()
        res = list(original_items) if original_items else []
        if author_items:
            if res and type(res[-1]).__name__ != "Divider":
                res.append(Divider())
            res.append(Header(text=hdr_text))
            res.extend(author_items)
        return res

    def prepend_settings(self, original_items=None) -> list:
        return self.append_settings(original_items)

    def _is_main_dialogs_screen(self, fragment) -> bool:
        try:
            if fragment is None:
                return False
            if str(fragment.getClass().getName()) != "org.telegram.ui.DialogsActivity":
                return False
            from hook_utils import get_private_field
            try:
                fid = get_private_field(fragment, "folderId")
                if fid is not None and int(fid) != 0:
                    return False
            except Exception:
                pass
            try:
                only_sel = get_private_field(fragment, "onlySelect")
                if bool(only_sel):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _get_current_dialogs_fragment(self):
        try:
            from java import jclass
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None and self._is_main_dialogs_screen(f):
                    return f
        except Exception:
            pass
        try:
            from client_utils import get_last_fragment
            f = get_last_fragment()
            if f is not None and self._is_main_dialogs_screen(f):
                return f
        except Exception:
            pass
        return None

    def _install_dialogs_hooks(self):
        if self._dialogs_hooks:
            return
        try:
            from hook_utils import find_class
            from base_plugin import MethodHook
            hook_all = getattr(self.plugin, "hook_all_methods", None)
            if hook_all is None:
                return
            dialogs_clazz = find_class("org.telegram.ui.DialogsActivity")
            if dialogs_clazz is None:
                return
            helper_ref = self

            class _MepDialogsHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        if helper_ref._stopped or not helper_ref._not_sub_verified:
                            return
                        if helper_ref._is_globally_dismissed() or helper_ref._is_globally_subscribed():
                            helper_ref._hide_hint_on_fragment(param.thisObject)
                            return
                        helper_ref._show_hint_on_fragment(param.thisObject)
                    except Exception:
                        pass

            h_cls = _MepDialogsHook()
            for mname in ("onResume", "onBecomeFullyVisible"):
                try:
                    uh = hook_all(dialogs_clazz, mname, h_cls)
                    if uh is not None:
                        if isinstance(uh, (list, tuple, set)):
                            self._dialogs_hooks.extend([h for h in uh if h is not None])
                        else:
                            self._dialogs_hooks.append(uh)
                except Exception:
                    pass
        except Exception:
            pass

    def _unhook_dialogs(self):
        unhook = getattr(self.plugin, "unhook_method", None)
        if unhook is not None:
            for h in self._dialogs_hooks:
                try:
                    unhook(h)
                except Exception:
                    pass
        self._dialogs_hooks = []

    def _dismiss_hint_forever(self, top_panel, cell):
        self._set_g_bool("sub_card_dismissed", True)
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._unhook_dialogs()
        try:
            from android.view import View
            if top_panel is not None and cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_on_fragment(self, fragment):
        try:
            if fragment is None:
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return
            cell = top_panel.findViewWithTag(self.HINT_TAG)
            if cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_now(self):
        def _ui():
            try:
                self._hide_hint_on_fragment(self._get_current_dialogs_fragment())
            except Exception:
                pass
        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(_ui)
        except Exception:
            pass

    def _show_hint_on_fragment(self, fragment):
        try:
            if self._stopped or not self._is_main_dialogs_screen(fragment):
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._hide_hint_on_fragment(fragment)
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return

            cell = None
            try:
                cell = top_panel.findViewWithTag(self.HINT_TAG)
            except Exception:
                cell = None

            if cell is not None:
                try:
                    if cell.getVisibility() == View.VISIBLE:
                        return
                except Exception:
                    pass

            if cell is None:
                from hook_utils import find_class
                from android_utils import OnClickListener
                hint_cls = find_class("org.telegram.ui.Cells.DialogsHintCell")
                if hint_cls is None:
                    return
                ctx = top_panel.getContext()
                if ctx is None:
                    return
                cell = hint_cls(ctx)
                try:
                    cell.setTag(self.HINT_TAG)
                except Exception:
                    pass
                try:
                    from org.telegram.ui.ActionBar import Theme
                    cell.setBackground(Theme.getSelectorDrawable(False))
                except Exception:
                    pass
                top_panel.addView(cell)

            title = self.tr("hint_title")
            sub = self.tr("hint_subtitle")
            try:
                cell.setText(title, sub, False, False)
            except Exception:
                try:
                    cell.setText(title, sub)
                except Exception:
                    pass

            from android_utils import OnClickListener
            links = self._get_links()
            url = str(links.get("channel_url") or "https://t.me/MaxExteraPlugins")

            def _on_click(v):
                self._recheck_on_resume = True
                self._open_url(url, v)

            def _on_close(v):
                self._dismiss_hint_forever(top_panel, cell)

            cell.setOnClickListener(OnClickListener(_on_click))
            try:
                cell.setOnCloseListener(OnClickListener(_on_close))
            except Exception:
                pass
            try:
                cell.updateColors()
            except Exception:
                pass
            try:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, True)
                else:
                    cell.setVisibility(View.VISIBLE)
            except Exception:
                pass
        except Exception:
            pass

    def _check_initial_subscription_flow(self):
        def flow():
            try:
                if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                    return
                if self.is_subscribed():
                    self._set_g_bool("sub_was_subscribed", True)
                    try:
                        self.plugin.set_setting("was_subscribed", True)
                    except Exception:
                        pass
                    self._unhook_dialogs()
                    return
                if self._stopped or self._is_globally_dismissed():
                    return
                self._not_sub_verified = True
                def _ui():
                    try:
                        if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                            return
                        frag = self._get_current_dialogs_fragment()
                        if frag is not None:
                            self._show_hint_on_fragment(frag)
                    except Exception:
                        pass
                from android_utils import run_on_ui_thread
                run_on_ui_thread(_ui)
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(flow, EXTERNAL_NETWORK_QUEUE, 1500)



class TodoListPlugin(BasePlugin):

    def on_app_event(self, event_type):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_event(event_type)

    def on_plugin_load(self):
        self._author_helper = AuthorChannelHelper(self, icon_sticker="MaxExteraPluginsStickers/21")
        self._author_helper.on_load()
        global _plugin_ref
        _plugin_ref = self
        self.add_menu_item(MenuItemData(
            menu_type=MenuItemType.CHAT_ACTION_MENU,
            text=_L("menu_todo_list", self),
            on_click=self._on_create,
            icon="msg_list",
            item_id="todo_create"
        ))
        self.add_menu_item(MenuItemData(
            menu_type=MenuItemType.MESSAGE_CONTEXT_MENU,
            text=_L("menu_todo_list", self),
            on_click=self._on_ctx_toggle,
            icon="msg_select",
            item_id="todo_toggle"
        ))
        self._setup_hooks()

    def on_plugin_unload(self):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_unload()
        global _plugin_ref, _msg_data_cache, _card_heights, _cell_height_state, _active_todo_cells, _attached_cell_refs
        _plugin_ref = None
        refs = list(_attached_cell_refs.values())
        _active_todo_cells.clear()
        _attached_cell_refs.clear()
        _msg_data_cache.clear()
        _card_heights.clear()
        _cell_height_state.clear()

        def cleanup_cells():
            for ref in refs:
                try:
                    cell = ref.get()
                    if cell is not None:
                        _remove_card(cell)
                        cell.requestLayout()
                        cell.invalidate()
                except Exception:
                    pass

        run_on_ui_thread(cleanup_cells)

    def _setup_hooks(self):
        if _render_disabled():
            return
        try:
            mo_cls = JClass.forName("org.telegram.messenger.MessageObject")
            cell_cls = JClass.forName("org.telegram.ui.Cells.ChatMessageCell")
            plugin = self

            class TextHook(MethodHook):
                def after_hooked_method(self, param):
                    if _plugin_ref is None:
                        return
                    try:
                        mo = param.thisObject
                        if mo is None or mo.messageOwner is None:
                            return
                        raw_obj = mo.messageOwner.message
                        if raw_obj is None:
                            return
                        raw = str(raw_obj)
                        if not raw.startswith(TODO_PREFIX):
                            return
                        parsed = parse_todo(raw)
                        if parsed is None:
                            return
                        mt = mo.messageText
                        base_text = str(mt) if mt is not None else raw
                        line_size = AndroidUtilities.dp(15)
                        if line_size <= 0:
                            line_size = 15
                        ssb = SpannableStringBuilder(base_text)
                        ssb.setSpan(ForegroundColorSpan(_to_jint(0x01000000)), 0, ssb.length(), SPAN_EXCL)
                        ssb.setSpan(AbsoluteSizeSpan(line_size, True), 0, ssb.length(), SPAN_EXCL)
                        mo.messageText = ssb
                    except Exception as e:
                        log("TodoList text hook: " + str(e))

            for m in mo_cls.getDeclaredMethods():
                if str(m.getName()) == "applyEntities":
                    try:
                        self.hook_method(m, TextHook())
                    except Exception:
                        pass

            class CardHook(MethodHook):
                def after_hooked_method(self, param):
                    if _plugin_ref is None:
                        return
                    try:
                        cell = param.thisObject
                        cid = _cell_id(cell)
                        mo = param.args[0]
                        if mo is None or mo.messageOwner is None or mo.messageOwner.message is None:
                            if cid in _active_todo_cells:
                                _remove_card(cell)
                            return
                        raw = str(mo.messageOwner.message)
                        if not raw.startswith(TODO_PREFIX):
                            if cid in _active_todo_cells:
                                _remove_card(cell)
                            return
                        parsed = parse_todo(raw)
                        if parsed is None:
                            if cid in _active_todo_cells:
                                _remove_card(cell)
                            return
                        key = _get_msg_key(mo)
                        if key is None:
                            if cid in _active_todo_cells:
                                _remove_card(cell)
                            return
                        _cache_put(_msg_data_cache, key, {"mo_ref": WeakReference(mo), "parsed": parsed})
                        expected_tag = _make_card_tag(key, raw)
                        existing_tag = _find_card_tag(cell) if cid in _active_todo_cells else None
                        if existing_tag == expected_tag:
                            existing_card = _find_card(cell)
                            if existing_card is not None:
                                tx, ty, card_w = _calc_position(cell, mo)
                                ch = existing_card.getMeasuredHeight()
                                if ch <= 0:
                                    ch = _card_heights.get(key, 0)
                                if ch > 0:
                                    existing_card.layout(tx, ty, tx + card_w, ty + ch)
                                    existing_card.invalidate()
                                    cell.invalidate()
                                    _fix_total_height(cell, mo, ch, key)
                                    return
                        if cid in _active_todo_cells:
                            _remove_card(cell)
                        plugin._attach_card(cell, mo, parsed, key, raw)
                    except Exception as e:
                        log("TodoList card hook: " + str(e))

            class MeasureHook(MethodHook):
                def after_hooked_method(self, param):
                    if _plugin_ref is None or not _active_todo_cells:
                        return
                    try:
                        cell = param.thisObject
                        if _cell_id(cell) not in _active_todo_cells:
                            return
                        card = _find_card(cell)
                        if card is None:
                            _active_todo_cells.discard(_cell_id(cell))
                            return
                        mo = _get_mo_from_cell(cell)
                        if mo is None:
                            return
                        key = _get_msg_key(mo)
                        if key is None:
                            return
                        ch = card.getMeasuredHeight()
                        if ch <= 0:
                            ch = _card_heights.get(key, 0)
                        if ch > 0:
                            tx, ty, card_w = _calc_position(cell, mo)
                            wSpec = View.MeasureSpec.makeMeasureSpec(card_w, View.MeasureSpec.EXACTLY)
                            hSpec = View.MeasureSpec.makeMeasureSpec(ch, View.MeasureSpec.EXACTLY)
                            card.measure(wSpec, hSpec)
                            _fix_total_height(cell, mo, ch, key)
                            try:
                                w = cell.getMeasuredWidth()
                                try:
                                    h = int(cell.totalHeight)
                                except Exception:
                                    h = int(get_private_field(cell, "totalHeight") or 0)
                                if h > 0 and w > 0:
                                    cell.setMeasuredDimension(w, h)
                            except Exception:
                                pass
                    except Exception as e:
                        log("TodoList measure hook: " + str(e))

            class LayoutHook(MethodHook):
                def after_hooked_method(self, param):
                    if _plugin_ref is None or not _active_todo_cells:
                        return
                    try:
                        cell = param.thisObject
                        if _cell_id(cell) not in _active_todo_cells:
                            return
                        card = _find_card(cell)
                        if card is None:
                            _active_todo_cells.discard(_cell_id(cell))
                            return
                        mo = _get_mo_from_cell(cell)
                        if mo is None:
                            return
                        key = _get_msg_key(mo)
                        if key is None:
                            return
                        ch = card.getMeasuredHeight()
                        if ch <= 0:
                            ch = _card_heights.get(key, 0)
                        if ch > 0:
                            tx, ty, card_w = _calc_position(cell, mo)
                            card.layout(tx, ty, tx + card_w, ty + ch)
                    except Exception as e:
                        log("TodoList layout hook: " + str(e))

            for m in cell_cls.getDeclaredMethods():
                name = str(m.getName())
                if name == "setMessageContent":
                    try:
                        self.hook_method(m, CardHook())
                    except Exception:
                        pass
                elif name == "onMeasure":
                    try:
                        self.hook_method(m, MeasureHook())
                    except Exception:
                        pass
                elif name == "onLayout":
                    try:
                        self.hook_method(m, LayoutHook())
                    except Exception:
                        pass
        except Exception as e:
            log("TodoList setup error: " + str(e))

    def _attach_card(self, cell, mo, parsed, key, raw):
        try:
            ctx = cell.getContext()
            card_tag = _make_card_tag(key, raw)
            card = _build_card(ctx, parsed, mo, key, card_tag)

            tx, ty, card_w = _calc_position(cell, mo)

            wSpec = View.MeasureSpec.makeMeasureSpec(card_w, View.MeasureSpec.EXACTLY)
            hSpec = View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
            card.measure(wSpec, hSpec)
            ch = card.getMeasuredHeight()
            _cache_put(_card_heights, key, ch)
            cell.addView(card)
            cid = _cell_id(cell)
            _active_todo_cells.add(cid)
            _attached_cell_refs[cid] = WeakReference(cell)
            card.measure(wSpec, hSpec)
            card.layout(tx, ty, tx + card_w, ty + ch)
            card.invalidate()
            cell.invalidate()

            _fix_total_height(cell, mo, ch, key)
        except Exception as e:
            log("TodoList attach: " + str(e))

    def _toggle_task_by_key(self, key, tid):
        try:
            data = _msg_data_cache.get(key)
            if not data:
                return
            m_ref = data.get("mo_ref")
            mo = m_ref.get() if m_ref is not None else None
            if not mo:
                return
            raw = str(mo.messageOwner.message)
            fresh = parse_todo(raw)
            if not fresh:
                return
            d = list(fresh["done"])
            if tid in d:
                d.remove(tid)
            else:
                d.append(tid)
            html = build_html(fresh["title"], fresh["sub"], fresh["tasks"], d)
            run_on_ui_thread(lambda: edit_message(mo, text=html, parse_mode="HTML"))
        except Exception as e:
            log("TodoList toggle: " + str(e))

    def _on_ctx_toggle(self, ctx_dict: Dict[str, Any]):
        frag = ctx_dict.get("fragment")
        msg = ctx_dict.get("message")
        if not frag or not msg:
            return
        try:
            raw = None
            try:
                if msg.messageOwner is not None and msg.messageOwner.message is not None:
                    raw = str(msg.messageOwner.message)
            except Exception:
                pass
            if not raw:
                return
            p = parse_todo(raw)
            if not p:
                return
            if not msg.isOut():
                BulletinHelper.show_error(_L("only_author_edit", self), frag)
                return
            run_on_ui_thread(lambda: self._show_toggle(frag, msg, p))
        except Exception as e:
            log("TodoList ctx: " + str(e))

    def _show_toggle(self, frag, msg, parsed):
        try:
            ctx = frag.getParentActivity()
            if not ctx:
                return
            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(ctx)
            title = parsed["title"]
            sub = parsed["sub"]
            tasks = parsed["tasks"]
            done = list(parsed["done"])

            sheet = LinearLayout(ctx)
            sheet.setOrientation(LinearLayout.VERTICAL)
            sheet.setBackground(_m3_shape(pal.surface_container_high, 28, 0))
            try:
                sheet.setElevation(0.0)
            except Exception:
                pass

            sheet.addView(_m3_drag_handle(ctx, pal))

            hdr = LinearLayout(ctx)
            hdr.setOrientation(LinearLayout.HORIZONTAL)
            hdr.setGravity(Gravity.CENTER_VERTICAL)
            hdr.setPadding(dp(24), dp(2), dp(24), dp(12))

            hdr_text_col = LinearLayout(ctx)
            hdr_text_col.setOrientation(LinearLayout.VERTICAL)

            title_tv = TextView(ctx)
            title_tv.setText(TODO_PREFIX + " " + title)
            title_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20)
            title_tv.setTypeface(Typeface.DEFAULT_BOLD)
            title_tv.setTextColor(_make_csl(pal.on_surface))
            hdr_text_col.addView(title_tv, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            if sub:
                sub_tv = TextView(ctx)
                sub_tv.setText(sub)
                sub_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5)
                sub_tv.setTextColor(_make_csl(pal.on_surface_variant))
                hdr_text_col.addView(sub_tv, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 2, 0, 0))

            hdr.addView(hdr_text_col, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0))

            counter_chip = TextView(ctx)
            counter_chip.setAllCaps(False)
            counter_chip.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5)
            counter_chip.setTypeface(Typeface.DEFAULT_BOLD)
            counter_chip.setTextColor(_make_csl(pal.on_primary_container))
            counter_chip.setPadding(dp(12), dp(5), dp(12), dp(5))
            counter_chip.setBackground(_m3_shape(pal.primary_container, 999, 999))
            try:
                counter_chip.setElevation(0.0)
            except Exception:
                pass
            clp_chip = LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT)
            clp_chip.setMargins(dp(12), 0, 0, 0)
            hdr.addView(counter_chip, clp_chip)
            sheet.addView(hdr, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            scroll = ScrollView(ctx)
            try:
                scroll.setOverScrollMode(View.OVER_SCROLL_NEVER)
            except Exception:
                pass
            cont = LinearLayout(ctx)
            cont.setOrientation(LinearLayout.VERTICAL)
            cont.setPadding(dp(16), dp(2), dp(16), dp(8))

            states = []
            total_tasks = len(tasks)

            def update_counter():
                c_done = sum(1 for x in states if x["done"])
                counter_chip.setText(str(c_done) + "/" + str(total_tasks))

            for i, t in enumerate(tasks):
                tid = i + 1
                is_done = tid in done
                row = LinearLayout(ctx)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                row.setPadding(dp(16), dp(13), dp(16), dp(13))
                try:
                    row.setElevation(0.0)
                except Exception:
                    pass

                frame, cview, chk, cs = _m3_checkbox(ctx, pal, is_done, size_dp=22)
                cp = LinearLayout.LayoutParams(cs, cs)
                cp.setMargins(0, 0, dp(14), 0)
                frame.setLayoutParams(cp)
                row.addView(frame)

                lb = TextView(ctx)
                lb.setText(t)
                lb.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
                lp = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0)
                lb.setLayoutParams(lp)
                row.addView(lb)

                st = {"done": is_done, "row": row, "cview": cview, "chk": chk, "lb": lb}

                def upd(s):
                    _style_m3_checkbox(s["cview"], s["chk"], pal, s["done"])
                    if s["done"]:
                        s["row"].setBackground(_m3_ripple(pal.secondary_container, pal.ripple, 20, 20))
                        s["lb"].setTextColor(_make_csl(pal.on_surface_variant))
                        s["lb"].setPaintFlags(s["lb"].getPaintFlags() | 0x10)
                    else:
                        s["row"].setBackground(_m3_ripple(pal.surface_container_low, pal.ripple, 20, 20))
                        s["lb"].setTextColor(_make_csl(pal.on_surface))
                        s["lb"].setPaintFlags(s["lb"].getPaintFlags() & ~0x10)

                upd(st)

                def on_click(v, s=st):
                    _m3_haptic(v)
                    s["done"] = not s["done"]
                    upd(s)
                    update_counter()

                row.setOnClickListener(OnClickListener(on_click))
                row.setClickable(True)
                states.append(st)
                cont.addView(row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 8))

            update_counter()
            scroll.addView(cont, LayoutHelper.createFrame(MATCH_PARENT, WRAP_CONTENT))
            sheet.addView(scroll, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, 1.0))

            nav_inset = _get_nav_bar_inset(ctx)
            bar = LinearLayout(ctx)
            bar.setOrientation(LinearLayout.HORIZONTAL)
            bar.setGravity(Gravity.CENTER_VERTICAL)
            bar.setPadding(dp(16), dp(12), dp(16), dp(16) + nav_inset)

            dlg_holder = [None]

            def on_cancel(v):
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            def on_edit(v):
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()
                nd = [idx + 1 for idx, s in enumerate(states) if s["done"]]
                p2 = {"title": title, "sub": sub, "tasks": tasks, "done": nd}
                run_on_ui_thread(lambda: self._show_edit(frag, msg, p2))

            def on_save(v):
                nd = [idx + 1 for idx, s in enumerate(states) if s["done"]]
                html = build_html(title, sub, tasks, nd)
                try:
                    edit_message(msg, text=html, parse_mode="HTML")
                except Exception as e:
                    log("TodoList save: " + str(e))
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            b_cancel = _m3_button(
                ctx, LocaleController.getString(R_tg.string.Cancel),
                0x00000000, pal.on_surface_variant, pal.ripple,
                pad_h_dp=14, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_cancel
            )
            bar.addView(b_cancel, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            spacer = View(ctx)
            bar.addView(spacer, LinearLayout.LayoutParams(0, 1, 1.0))

            b_edit = _m3_button(
                ctx, _L("edit_neutral_btn", self),
                pal.secondary_container, pal.on_secondary_container, pal.ripple,
                pad_h_dp=16, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_edit
            )
            bar.addView(b_edit, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT, 0, 0, 8, 0))

            b_save = _m3_button(
                ctx, _L("save_btn", self),
                pal.primary, pal.on_primary, pal.ripple_primary,
                pad_h_dp=20, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_save
            )
            bar.addView(b_save, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            sheet.addView(bar, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            dlg = _create_m3_sheet_dialog(ctx, sheet, cancel_on_touch_outside=False)
            dlg_holder[0] = dlg
            dlg.show()
        except Exception as e:
            log("TodoList toggle dialog: " + str(e))

    def _show_edit(self, frag, msg, parsed):
        try:
            ctx = frag.getParentActivity()
            if not ctx:
                return
            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(ctx)
            ti = []

            sheet = LinearLayout(ctx)
            sheet.setOrientation(LinearLayout.VERTICAL)
            sheet.setBackground(_m3_shape(pal.surface_container_high, 28, 0))
            try:
                sheet.setElevation(0.0)
            except Exception:
                pass

            sheet.addView(_m3_drag_handle(ctx, pal))

            title_hdr = TextView(ctx)
            title_hdr.setText(_L("edit_todo_title", self))
            title_hdr.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20)
            title_hdr.setTypeface(Typeface.DEFAULT_BOLD)
            title_hdr.setTextColor(_make_csl(pal.on_surface))
            title_hdr.setPadding(dp(24), dp(2), dp(24), dp(12))
            sheet.addView(title_hdr, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            scroll = ScrollView(ctx)
            try:
                scroll.setOverScrollMode(View.OVER_SCROLL_NEVER)
            except Exception:
                pass
            cont = LinearLayout(ctx)
            cont.setOrientation(LinearLayout.VERTICAL)
            cont.setPadding(dp(16), dp(2), dp(16), dp(8))

            meta_card = LinearLayout(ctx)
            meta_card.setOrientation(LinearLayout.VERTICAL)
            meta_card.setPadding(dp(14), dp(14), dp(14), dp(14))
            meta_card.setBackground(_m3_shape(pal.surface_container, 20, 20))
            try:
                meta_card.setElevation(0.0)
            except Exception:
                pass

            te = _m3_input(ctx, pal, hint=_L("list_title_hint", self), text=parsed["title"], text_size_dp=16, bold=True)
            meta_card.addView(te, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 10))

            se = _m3_input(ctx, pal, hint=_L("subtitle_hint", self), text=parsed["sub"] or "", text_size_dp=14, bold=False)
            meta_card.addView(se, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            cont.addView(meta_card, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 12))

            tc = LinearLayout(ctx)
            tc.setOrientation(LinearLayout.VERTICAL)
            cont.addView(tc, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            def add_row(init="", is_done=False):
                if len(ti) >= MAX_TASKS:
                    BulletinHelper.show_error(_L("max_tasks_err", self, max=MAX_TASKS), frag)
                    return
                row = LinearLayout(ctx)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                row.setPadding(dp(12), dp(8), dp(8), dp(8))
                row.setBackground(_m3_shape(pal.surface_container, 20, 20))
                try:
                    row.setElevation(0.0)
                except Exception:
                    pass

                frame, cview, chk, cs = _m3_checkbox(ctx, pal, is_done, size_dp=22)
                cp = LinearLayout.LayoutParams(cs, cs)
                cp.setMargins(0, 0, dp(10), 0)
                frame.setLayoutParams(cp)
                frame.setClickable(True)
                row.addView(frame)

                ed = _m3_input(ctx, pal, hint=_L("task_hint", self, num=len(ti) + 1), text=init, text_size_dp=14.5, bold=False)
                if is_done:
                    ed.setPaintFlags(ed.getPaintFlags() | 0x10)
                    ed.setTextColor(_make_csl(pal.on_surface_variant))
                ep = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0)
                ed.setLayoutParams(ep)
                row.addView(ed)

                st = {"done": is_done, "cview": cview, "chk": chk}

                def toggle_done(v, s=st, e_ed=ed):
                    _m3_haptic(v)
                    s["done"] = not s["done"]
                    _style_m3_checkbox(s["cview"], s["chk"], pal, s["done"])
                    if s["done"]:
                        e_ed.setPaintFlags(e_ed.getPaintFlags() | 0x10)
                        e_ed.setTextColor(_make_csl(pal.on_surface_variant))
                    else:
                        e_ed.setPaintFlags(e_ed.getPaintFlags() & ~0x10)
                        e_ed.setTextColor(_make_csl(pal.on_surface))

                frame.setOnClickListener(OnClickListener(toggle_done))

                rb = TextView(ctx)
                rb.setText("✕")
                rb.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
                rb.setTextColor(_make_csl(pal.on_surface_variant))
                rb.setGravity(Gravity.CENTER)
                rb.setBackground(_m3_ripple(0x00000000, pal.ripple, 999, 999))
                rb.setClickable(True)
                rlp = LinearLayout.LayoutParams(dp(34), dp(34))
                rlp.setMargins(dp(6), 0, 0, 0)
                rb.setLayoutParams(rlp)

                entry = {"row": row, "input": ed, "state": st}
                ti.append(entry)

                def rm(v, e=entry):
                    _m3_haptic(v)
                    if e in ti:
                        ti.remove(e)
                        tc.removeView(e["row"])
                        for idx, x in enumerate(ti):
                            x["input"].setHint(_L("task_hint", self, num=idx + 1))

                rb.setOnClickListener(OnClickListener(rm))
                row.addView(rb)
                tc.addView(row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 8))

            for i, t in enumerate(parsed["tasks"]):
                add_row(t, (i + 1) in parsed["done"])

            add_btn = _m3_button(
                ctx, _L("add_task_btn", self),
                pal.secondary_container, pal.on_secondary_container, pal.ripple,
                pad_h_dp=18, pad_v_dp=10, text_size_dp=14, bold=True,
                on_click=lambda v: add_row()
            )
            cont.addView(add_btn, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 4, 0, 4))

            scroll.addView(cont, LayoutHelper.createFrame(MATCH_PARENT, WRAP_CONTENT))
            sheet.addView(scroll, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, 1.0))

            nav_inset = _get_nav_bar_inset(ctx)
            bar = LinearLayout(ctx)
            bar.setOrientation(LinearLayout.HORIZONTAL)
            bar.setGravity(Gravity.CENTER_VERTICAL)
            bar.setPadding(dp(16), dp(12), dp(16), dp(16) + nav_inset)

            dlg_holder = [None]

            def on_cancel(v):
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            def on_save(v):
                tt = te.getText().toString().strip()
                if not tt:
                    BulletinHelper.show_error(_L("enter_title_err", self), frag)
                    return
                if len(tt) > MAX_TITLE_LEN:
                    BulletinHelper.show_error(_L("title_long_err", self), frag)
                    return
                st_text = se.getText().toString().strip()
                tasks = []
                done = []
                for idx, e in enumerate(ti):
                    t = e["input"].getText().toString().strip()
                    if t:
                        tasks.append(t[:MAX_TASK_LEN])
                        if e["state"]["done"]:
                            done.append(len(tasks))
                if not tasks:
                    BulletinHelper.show_error(_L("add_one_task_err", self), frag)
                    return
                html = build_html(tt, st_text, tasks, done)
                try:
                    edit_message(msg, text=html, parse_mode="HTML")
                except Exception as e:
                    log("TodoList edit save: " + str(e))
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            b_cancel = _m3_button(
                ctx, LocaleController.getString(R_tg.string.Cancel),
                0x00000000, pal.on_surface_variant, pal.ripple,
                pad_h_dp=16, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_cancel
            )
            bar.addView(b_cancel, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            spacer = View(ctx)
            bar.addView(spacer, LinearLayout.LayoutParams(0, 1, 1.0))

            b_save = _m3_button(
                ctx, _L("save_btn", self),
                pal.primary, pal.on_primary, pal.ripple_primary,
                pad_h_dp=22, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_save
            )
            bar.addView(b_save, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            sheet.addView(bar, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            dlg = _create_m3_sheet_dialog(ctx, sheet, cancel_on_touch_outside=False)
            dlg_holder[0] = dlg
            dlg.show()
        except Exception as e:
            log("TodoList edit dialog: " + str(e))

    def _on_create(self, ctx_dict: Dict[str, Any]):
        frag = ctx_dict.get("fragment")
        did = ctx_dict.get("dialog_id")
        if not frag or not did:
            return
        topic_id = 0
        try:
            topic_id = int(frag.getTopicId())
        except Exception:
            pass
        run_on_ui_thread(lambda: self._show_create(frag, did, topic_id))

    def _show_create(self, frag, did, topic_id=0):
        try:
            ctx = frag.getParentActivity()
            if not ctx:
                return
            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(ctx)
            ti = []

            sheet = LinearLayout(ctx)
            sheet.setOrientation(LinearLayout.VERTICAL)
            sheet.setBackground(_m3_shape(pal.surface_container_high, 28, 0))
            try:
                sheet.setElevation(0.0)
            except Exception:
                pass

            sheet.addView(_m3_drag_handle(ctx, pal))

            title_hdr = TextView(ctx)
            title_hdr.setText(TODO_PREFIX + " " + _L("new_todo_title", self))
            title_hdr.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20)
            title_hdr.setTypeface(Typeface.DEFAULT_BOLD)
            title_hdr.setTextColor(_make_csl(pal.on_surface))
            title_hdr.setPadding(dp(24), dp(2), dp(24), dp(12))
            sheet.addView(title_hdr, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            scroll = ScrollView(ctx)
            try:
                scroll.setOverScrollMode(View.OVER_SCROLL_NEVER)
            except Exception:
                pass
            cont = LinearLayout(ctx)
            cont.setOrientation(LinearLayout.VERTICAL)
            cont.setPadding(dp(16), dp(2), dp(16), dp(8))

            meta_card = LinearLayout(ctx)
            meta_card.setOrientation(LinearLayout.VERTICAL)
            meta_card.setPadding(dp(14), dp(14), dp(14), dp(14))
            meta_card.setBackground(_m3_shape(pal.surface_container, 20, 20))
            try:
                meta_card.setElevation(0.0)
            except Exception:
                pass

            te = _m3_input(ctx, pal, hint=_L("list_title_hint", self), text="", text_size_dp=16, bold=True)
            meta_card.addView(te, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 10))

            se = _m3_input(ctx, pal, hint=_L("subtitle_hint", self), text="", text_size_dp=14, bold=False)
            meta_card.addView(se, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            cont.addView(meta_card, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 12))

            tc = LinearLayout(ctx)
            tc.setOrientation(LinearLayout.VERTICAL)
            cont.addView(tc, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            def add_row(init=""):
                if len(ti) >= MAX_TASKS:
                    BulletinHelper.show_error(_L("max_tasks_err", self, max=MAX_TASKS), frag)
                    return
                row = LinearLayout(ctx)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                row.setPadding(dp(12), dp(8), dp(8), dp(8))
                row.setBackground(_m3_shape(pal.surface_container, 20, 20))
                try:
                    row.setElevation(0.0)
                except Exception:
                    pass

                frame, _cview, _chk, cs = _m3_checkbox(ctx, pal, False, size_dp=20)
                cp = LinearLayout.LayoutParams(cs, cs)
                cp.setMargins(0, 0, dp(10), 0)
                frame.setLayoutParams(cp)
                row.addView(frame)

                ed = _m3_input(ctx, pal, hint=_L("task_hint", self, num=len(ti) + 1), text=init, text_size_dp=14.5, bold=False)
                ep = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.0)
                ed.setLayoutParams(ep)
                row.addView(ed)

                rb = TextView(ctx)
                rb.setText("✕")
                rb.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
                rb.setTextColor(_make_csl(pal.on_surface_variant))
                rb.setGravity(Gravity.CENTER)
                rb.setBackground(_m3_ripple(0x00000000, pal.ripple, 999, 999))
                rb.setClickable(True)
                rlp = LinearLayout.LayoutParams(dp(34), dp(34))
                rlp.setMargins(dp(6), 0, 0, 0)
                rb.setLayoutParams(rlp)

                entry = {"row": row, "input": ed}
                ti.append(entry)

                def rm(v, e=entry):
                    _m3_haptic(v)
                    if e in ti:
                        ti.remove(e)
                        tc.removeView(e["row"])
                        for idx, x in enumerate(ti):
                            x["input"].setHint(_L("task_hint", self, num=idx + 1))

                rb.setOnClickListener(OnClickListener(rm))
                row.addView(rb)
                tc.addView(row, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 0, 0, 8))

            add_row()
            add_row()

            add_btn = _m3_button(
                ctx, _L("add_task_btn", self),
                pal.secondary_container, pal.on_secondary_container, pal.ripple,
                pad_h_dp=18, pad_v_dp=10, text_size_dp=14, bold=True,
                on_click=lambda v: add_row()
            )
            cont.addView(add_btn, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT, 0, 4, 0, 4))

            scroll.addView(cont, LayoutHelper.createFrame(MATCH_PARENT, WRAP_CONTENT))
            sheet.addView(scroll, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, 1.0))

            nav_inset = _get_nav_bar_inset(ctx)
            bar = LinearLayout(ctx)
            bar.setOrientation(LinearLayout.HORIZONTAL)
            bar.setGravity(Gravity.CENTER_VERTICAL)
            bar.setPadding(dp(16), dp(12), dp(16), dp(16) + nav_inset)

            dlg_holder = [None]

            def on_cancel(v):
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            def on_send(v):
                tt = te.getText().toString().strip()
                if not tt:
                    BulletinHelper.show_error(_L("enter_title_err", self), frag)
                    return
                if len(tt) > MAX_TITLE_LEN:
                    BulletinHelper.show_error(_L("title_long_err", self), frag)
                    return
                st_text = se.getText().toString().strip()
                tasks = []
                for e in ti:
                    t = e["input"].getText().toString().strip()
                    if t:
                        tasks.append(t[:MAX_TASK_LEN])
                if not tasks:
                    BulletinHelper.show_error(_L("add_one_task_err", self), frag)
                    return
                html = build_html(tt, st_text, tasks)
                reply_msg = _build_topic_reply(did, topic_id)
                if reply_msg is not None:
                    send_text(did, html, parse_mode="HTML", replyToMsg=reply_msg, replyToTopMsg=reply_msg)
                else:
                    send_text(did, html, parse_mode="HTML")
                if dlg_holder[0] is not None:
                    dlg_holder[0].dismiss()

            b_cancel = _m3_button(
                ctx, LocaleController.getString(R_tg.string.Cancel),
                0x00000000, pal.on_surface_variant, pal.ripple,
                pad_h_dp=16, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_cancel
            )
            bar.addView(b_cancel, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            spacer = View(ctx)
            bar.addView(spacer, LinearLayout.LayoutParams(0, 1, 1.0))

            b_send = _m3_button(
                ctx, _L("send_btn", self),
                pal.primary, pal.on_primary, pal.ripple_primary,
                pad_h_dp=22, pad_v_dp=10, text_size_dp=14, bold=True, on_click=on_send
            )
            bar.addView(b_send, LayoutHelper.createLinear(WRAP_CONTENT, WRAP_CONTENT))

            sheet.addView(bar, LayoutHelper.createLinear(MATCH_PARENT, WRAP_CONTENT))

            dlg = _create_m3_sheet_dialog(ctx, sheet, cancel_on_touch_outside=False)
            dlg_holder[0] = dlg
            dlg.show()
        except Exception as e:
            log("TodoList create: " + str(e))

    def _open_url(self, url):
        def handler(view):
            try:
                from org.telegram.messenger.browser import Browser
                ctx = view.getContext()
                Browser.openUrl(ctx, url)
            except Exception:
                pass
        return handler

    def _on_lang_changed(self, new_index: int):
        try:
            self.set_setting("lang", int(new_index), reload_settings=True)
        except Exception as e:
            log("TodoList lang change: " + str(e))

    def _on_emoji_changed(self, v: str):
        pass

    def create_settings(self):
        try:
            items = self._inner_create_settings()
        except Exception:
            items = []
        if hasattr(self, '_author_helper'):
            return self._author_helper.append_settings(items)
        return items

    def _inner_create_settings(self):
        return [
            Header(text=_L("header_loc", self)),
            Selector(
                key="lang",
                text=_L("lang_select", self),
                default=0,
                items=["English", "Русский"],
                icon="msg_translate",
                on_change=self._on_lang_changed,
            ),
            Header(text=_L("header_custom", self)),
            Input(
                key="emoji_done",
                text=_L("done_emoji_title", self),
                default=DEFAULT_DONE,
                subtext=_L("done_emoji_sub", self, def_emoji=DEFAULT_DONE),
                on_change=self._on_emoji_changed,
            ),
            Input(
                key="emoji_pending",
                text=_L("pending_emoji_title", self),
                default=DEFAULT_PENDING,
                subtext=_L("pending_emoji_sub", self, def_emoji=DEFAULT_PENDING),
                on_change=self._on_emoji_changed,
            ),
        ]
