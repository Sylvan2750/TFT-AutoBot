import sys
import mss
import cv2
import numpy as np
import pyautogui
import time
import random
import keyboard
from pathlib import Path
import tkinter as tk
from tkinter import scrolledtext
from threading import Thread, Lock
from datetime import datetime
from PIL import Image

pyautogui.FAILSAFE = False

# 基础配置
MATCH_THRESHOLD = 0.85
GAME_MONITOR = {"top": 106, "left": 325, "width": 1263, "height": 782}
STOP_KEY = "f8"
ACCEPT_MAX_WAIT = 600
BATTLE_WAIT_MINUTE = 10
ENTER_GAME_WAIT_MAX = 600
MAX_ACCEPT_RETRY = 10

# 区分打包后 / 源码运行的资源根目录
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

# 模板图片路径常量
TPL_FIND_PATH = BASE_DIR / "assets" / "1.png"
TPL_MODE_BTN = BASE_DIR / "assets" / "1-2.png"
TPL_ACCEPT_PATH = BASE_DIR / "assets" / "2.png"
TPL_STATE_SEARCHING_NO_ACCEPT = BASE_DIR / "assets" / "2-2.png"
TPL_STATE_SEARCHING_HAS_ACCEPT = BASE_DIR / "assets" / "2-3.png"
TPL_ACCEPT_STATE_FLAG = BASE_DIR / "assets" / "2-1.png"
TPL_INGAME_SETTING = BASE_DIR / "assets" / "3.png"
TPL_PLAYER_LIST = BASE_DIR / "assets" / "3-3.png"
TPL_LOOT1 = BASE_DIR / "assets" / "3-4.png"
TPL_LOOT2 = BASE_DIR / "assets" / "3-5.png"
TPL_LOOT3 = BASE_DIR / "assets" / "3-6.png"
TPL_SURRENDER_BTN = BASE_DIR / "assets" / "3-1.png"
TPL_SURRENDER_CONFIRM = BASE_DIR / "assets" / "4.png"
TPL_RETURN_LOBBY = BASE_DIR / "assets" / "5.png"

# 全局状态
lock = Lock()
running = False
game_count = 0
end_limit = None
MAX_LOG_LINES = 500

# 界面控件全局变量
root = None
label_var = None
status_var = None
end_limit_var = None
log_text = None
tip = None
status_label = None

# 日志输出，同时打印控制台 + 写入tk日志框
def log(msg):
    now = datetime.now().strftime("[%H:%M:%S]")
    line = f"{now} {msg}"
    print(line)
    if root is None or log_text is None:
        return

    def append_log():
        lines = log_text.get("1.0", tk.END).splitlines()
        if len(lines) >= MAX_LOG_LINES:
            log_text.delete("1.0", f"{len(lines) - MAX_LOG_LINES + 1}.0")
        log_text.insert(tk.END, line + "\n")
        log_text.see(tk.END)

    root.after(0, append_log)

# 清空日志框
def clear_log():
    if log_text is not None:
        log_text.delete("1.0", tk.END)

# 查找模板，返回全部匹配坐标
def find_all_template(template_path: Path, monitor):
    if not template_path.exists():
        return []
    try:
        img = Image.open(template_path).convert("L")
        template = np.array(img)
    except Exception:
        return []
    w, h = template.shape[::-1]
    try:
        with mss.MSS() as sct:
            screen = np.array(sct.grab(monitor))
    except Exception:
        return []
    gray = cv2.cvtColor(screen, cv2.COLOR_BGRA2GRAY)
    res = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
    loc = np.where(res >= MATCH_THRESHOLD)
    points = list(zip(*loc[::-1]))
    result = []
    for pt in points:
        cx = int(monitor["left"] + pt[0] + w // 2)
        cy = int(monitor["top"] + pt[1] + h // 2)
        result.append((cx, cy))
    return result

# 查找模板，只返回第一个匹配结果
def find_template(template_path: Path, monitor):
    all_pos = find_all_template(template_path, monitor)
    if all_pos:
        return all_pos[0], "识别成功"
    else:
        return None, "画面未找到目标"

# 左键点击封装
def left_click_point(pos):
    if pos is None:
        return
    x, y = pos
    log(f"👉 左键点击按钮，坐标：{x}, {y}")
    pyautogui.moveTo(x, y, duration=random.uniform(0.15, 0.35))
    pyautogui.mouseDown(button="left")
    time.sleep(random.uniform(0.05, 0.15))
    pyautogui.mouseUp(button="left")
    time.sleep(random.uniform(0.4, 0.9))

# 右键拾取战利品封装
def right_click_loot(pos):
    if pos is None:
        return
    x, y = pos
    log(f"👉 右键拾取战利品，坐标：{x}, {y}")
    pyautogui.moveTo(x, y, duration=random.uniform(0.15, 0.35))
    pyautogui.mouseDown(button="right")
    time.sleep(random.uniform(0.05, 0.15))
    pyautogui.mouseUp(button="right")

# 随机移动鼠标，防止遮挡识别
def move_mouse_away():
    x = random.randint(GAME_MONITOR["left"] + 20, GAME_MONITOR["left"] + GAME_MONITOR["width"] - 20)
    y = random.randint(GAME_MONITOR["top"] + 20, GAME_MONITOR["top"] + GAME_MONITOR["height"] - 20)
    pyautogui.moveTo(x, y, duration=random.uniform(0.2, 0.4))
    log(f"🐭 鼠标挪开，避免遮挡：{x}, {y}")

# 线程安全读取运行标记
def check_running():
    with lock:
        return running

# 更新局数计数并同步界面
def set_count(val):
    global game_count
    with lock:
        game_count = val
        if label_var is not None and root is not None:
            root.after(0, lambda: label_var.set(f"当前运行第几局：{game_count}"))

# 更新界面状态文字和颜色
def set_status(text, color="#dddddd"):
    if status_var is not None and root is not None:
        root.after(0, lambda: status_var.set(text))
    if status_label is not None:
        status_label.config(fg=color)

# 判断画面是否还存在大厅/匹配相关元素
def any_lobby_element_exists():
    pos_mode, _ = find_template(TPL_MODE_BTN, GAME_MONITOR)
    pos_accept, _ = find_template(TPL_ACCEPT_PATH, GAME_MONITOR)
    pos_s22, _ = find_template(TPL_STATE_SEARCHING_NO_ACCEPT, GAME_MONITOR)
    pos_s23, _ = find_template(TPL_STATE_SEARCHING_HAS_ACCEPT, GAME_MONITOR)
    pos_flag, _ = find_template(TPL_ACCEPT_STATE_FLAG, GAME_MONITOR)
    pos_find, _ = find_template(TPL_FIND_PATH, GAME_MONITOR)
    return any([pos_mode, pos_accept, pos_s22, pos_s23, pos_flag, pos_find])

# 设置结束局数，校验输入范围
def set_end_limit(text):
    global end_limit
    try:
        n = int(text)
        if 1 <= n <= 100:
            with lock:
                end_limit = n
            if end_limit_var is not None:
                end_limit_var.set(f"设置结束局数：{n}")
            log(f"✅ 已设置结束局数：{n}")
        else:
            log("❌ 范围必须是 1～100")
    except ValueError:
        log("❌ 只能输入整数")

# 主脚本循环
def bot_loop():
    global running, game_count, end_limit
    set_status("运行中", "#44dd88")
    log(f"脚本启动，按下 {STOP_KEY.upper()} 停止（也可通过界面按钮）")
    log(f"BASE_DIR = {BASE_DIR}")
    try:
        # 持续循环对局流程
        while check_running():
            if not check_running():
                break
            # 寻找对局按钮
            pos_find, msg_find = find_template(TPL_FIND_PATH, GAME_MONITOR)
            log(f"【寻找对局】{msg_find}")
            time.sleep(1)
            if pos_find is not None:
                log(f"✅ 找到寻找对局按钮，点击 {pos_find}")
                left_click_point(pos_find)
                time.sleep(2)
                accept_ok = False
                start_search = time.time()
                accept_retry_count = 0
                # 等待匹配、接受对局流程
                while time.time() - start_search < ACCEPT_MAX_WAIT and check_running():
                    if keyboard.is_pressed(STOP_KEY):
                        log("\n检测到停止热键")
                        return
                    # 大厅元素消失，判定进入游戏流程
                    if not any_lobby_element_exists():
                        log("✅ 大厅、匹配弹窗元素全部消失，进入游戏内检测阶段")
                        accept_ok = True
                        break
                    # 识别接受按钮，重试点击
                    pos_accept_btn, _ = find_template(TPL_ACCEPT_PATH, GAME_MONITOR)
                    if pos_accept_btn is not None and accept_retry_count < MAX_ACCEPT_RETRY:
                        accept_retry_count += 1
                        log(f"🔔 识别到 2.png 接受按钮，第 {accept_retry_count}次点击")
                        left_click_point(pos_accept_btn)
                        move_mouse_away()
                        time.sleep(3.0)
                        continue
                    state_no_accept, _ = find_template(TPL_STATE_SEARCHING_NO_ACCEPT, GAME_MONITOR)
                    state_has_accept, _ = find_template(TPL_STATE_SEARCHING_HAS_ACCEPT, GAME_MONITOR)
                    pos_accept_flag, _ = find_template(TPL_ACCEPT_STATE_FLAG, GAME_MONITOR)
                    pos_mode_btn, _ = find_template(TPL_MODE_BTN, GAME_MONITOR)
                    # 不同匹配状态分支处理
                    if state_no_accept is not None:
                        log("🔄 识别到 2-2.png：正在寻找对局，接受按钮未弹出，继续等待")
                        time.sleep(5)
                        continue
                    if state_has_accept is not None:
                        log("🔔 识别到 2-3.png：标记显示应有接受按钮，继续扫描")
                        time.sleep(2)
                        continue
                    if pos_accept_flag is not None:
                        log("✅ 识别到 2-1.png（等待接受标记），继续等待接受按钮")
                        time.sleep(2)
                        continue
                    if pos_mode_btn is not None:
                        log("🔄 识别到 1-2.png 模式选择按钮，点击")
                        left_click_point(pos_mode_btn)
                        time.sleep(5)
                        continue
                    # 接受按钮重试耗尽
                    if accept_retry_count >= MAX_ACCEPT_RETRY:
                        log("⚠️ 接受按钮重试次数已达上限，放弃本轮接受")
                        break
                    log("⌛ 未识别到相关标记，重新扫描寻找对局")
                    pos_f, _ = find_template(TPL_FIND_PATH, GAME_MONITOR)
                    if pos_f is not None:
                        log("🔄 找到寻找对局按钮，重新发起匹配")
                        left_click_point(pos_f)
                        time.sleep(3)
                    time.sleep(1)
                # 匹配接受失败，回到外层循环重新开始
                if not accept_ok:
                    log("⚠️ 接受对局流程超时 / 重试耗尽，回到大厅重试")
                    continue
                # 等待进入游戏，识别玩家列表标识
                log("🔍 等待识别游戏内标识 3-3.png")
                start_enter_game = time.time()
                enter_success = False
                while time.time() - start_enter_game < ENTER_GAME_WAIT_MAX and check_running():
                    if keyboard.is_pressed(STOP_KEY):
                        log("\n检测到停止热键")
                        return
                    pos_player_list, _ = find_template(TPL_PLAYER_LIST, GAME_MONITOR)
                    if pos_player_list is not None:
                        enter_success = True
                        break
                    time.sleep(1.2)
                if not enter_success:
                    log("⚠️ 等待游戏内标识 3-3.png 超时")
                    continue
                # 对局开始，更新局数，设置投降时间点
                log("✅ 识别到 3-3.png，对局计时开始")
                game_count += 1
                set_count(game_count)
                in_game_start = time.time()
                surrender_time = in_game_start + BATTLE_WAIT_MINUTE * 60
                last_print = 0  # 存时间戳
                last_loot_scan = 0
                # 对局内主循环，直到投降时间到
                while time.time() < surrender_time and check_running():
                    if keyboard.is_pressed(STOP_KEY):
                        log("\n检测到停止热键")
                        return
                    now = time.time()
                    remain = int(surrender_time - now)
                    m = remain // 60
                    s = remain % 60
                    # 每1分钟打印一次倒计时：距离上次打印 >=60秒
                    if now - last_print >= 60:
                        log(f"【对局计时】距离投降还有 {m}分{s}秒")
                        last_print = now
                    now = time.time()
                    elapsed = now - in_game_start
                    # 战利品检测区间：35s ~ 210s
                    if 35 <= elapsed < 210:
                        if now - last_loot_scan >= 10:
                            last_loot_scan = now
                            loot_pos1 = find_all_template(TPL_LOOT1, GAME_MONITOR)
                            loot_pos2 = find_all_template(TPL_LOOT2, GAME_MONITOR)
                            loot_pos3 = find_all_template(TPL_LOOT3, GAME_MONITOR)
                            all_loot = loot_pos1 + loot_pos2 + loot_pos3
                            # 按 x+y 从小到大排序拾取顺序
                            all_loot.sort(key=lambda p: p[0] + p[1])
                            if all_loot:
                                log(f"✅ 检测到战利品，开始依次拾取")
                                for idx, pos in enumerate(all_loot):
                                    if not check_running():
                                        break
                                    log(f"拾取战利品 {idx+1}/{len(all_loot)}")
                                    right_click_loot(pos)
                                    if idx + 1 < len(all_loot):
                                        time.sleep(3)
                    time.sleep(1)
                # 到达时间，开始投降流程：点击设置 → 发起投降
                log("⏰ 到达时间，开始投降流程：点击设置 → 发起投降")
                # 打开设置面板
                while check_running():
                    pos_setting, msg = find_template(TPL_INGAME_SETTING, GAME_MONITOR)
                    log(f"【投降流程-找设置】{msg}")
                    if pos_setting:
                        left_click_point(pos_setting)
                        time.sleep(random.uniform(0.7, 1.2))
                        break
                    time.sleep(0.8)
                # 找到发起投降按钮并点击
                while check_running():
                    pos_sur_btn, msg = find_template(TPL_SURRENDER_BTN, GAME_MONITOR)
                    log(f"【投降流程-找发起投降按钮】{msg} 坐标：{pos_sur_btn}")
                    time.sleep(0.8)
                    if pos_sur_btn:
                        time.sleep(1.0)
                        left_click_point(pos_sur_btn)
                        break
                    time.sleep(0.8)
                # ==========【改造后的等待投降确认按钮逻辑】==========
                log("【等待投降确认按钮】")
                wait_confirm_start = time.time()
                confirm_ok = False
                while check_running():
                    pos_sure, msg_sure = find_template(TPL_SURRENDER_CONFIRM, GAME_MONITOR)
                    log(f"【投降确认】{msg_sure}")
                    if pos_sure is not None:
                        log(f"点击投降确认 {pos_sure}")
                        time.sleep(random.uniform(2.0, 3.0))
                        left_click_point(pos_sure)
                        time.sleep(2)
                        confirm_ok = True
                        break
                    elapsed_wait = time.time() - wait_confirm_start
                    # 超过8秒没找到确认弹窗，检测发起投降按钮
                    if elapsed_wait >= 8:
                        log("⚠️ 等待投降确认超过8秒，检测发起投降按钮")
                        pos_sur_btn_recheck, _ = find_template(TPL_SURRENDER_BTN, GAME_MONITOR)
                        if pos_sur_btn_recheck is not None:
                            log("🔔 识别到发起投降按钮，说明确认弹窗未弹出，重新点击发起投降")
                            time.sleep(2.0)
                            left_click_point(pos_sur_btn_recheck)
                            # 重置计时，重新等待确认弹窗
                            wait_confirm_start = time.time()
                    time.sleep(1.2)
                if not confirm_ok:
                    log("⚠️ 退出投降确认等待循环")
                # =================================================
                # ==========【修复后的等待结算返回逻辑】==========
                log("【等待结算返回按钮】")
                time.sleep(2)
                wait_return_start = time.time()
                while check_running():
                    pos_return, msg_return = find_template(TPL_RETURN_LOBBY, GAME_MONITOR)
                    log(f"【结算返回】{msg_return}")
                    if pos_return is not None:
                        log(f"点击返回大厅 {pos_return}")
                        time.sleep(2)
                        left_click_point(pos_return)
                        log("✅ 回到大厅")
                        break
                    elapsed_wait = time.time() - wait_return_start
                    # 等待超过8秒，同时检测投降确认弹窗
                    if elapsed_wait >= 8:
                        log("⚠️ 等待返回超过8秒，额外检测投降确认按钮")
                        pos_sure_recheck, _ = find_template(TPL_SURRENDER_CONFIRM, GAME_MONITOR)
                        if pos_sure_recheck is not None:
                            log(f"🔔 重新识别到投降确认弹窗，再次点击 {pos_sure_recheck}")
                            time.sleep(random.uniform(2.0, 3.0))
                            left_click_point(pos_sure_recheck)
                    time.sleep(3)
                # =================================================
                # 判断是否达到设定结束局数，停止脚本
                with lock:
                    if end_limit is not None and game_count >= end_limit:
                        log(f"✅ 已到达设置结束局数 {end_limit}，脚本停止")
                        running = False
                        break
            else:
                log("❌ 本轮没有找到寻找对局按钮，等待下一轮扫描")
                time.sleep(1.2)
    except KeyboardInterrupt:
        log("\n收到 Ctrl+C 停止信号")
    except Exception as e:
        log("bot 异常：" + str(e))
    finally:
        with lock:
            running = False
        set_status("已停止", "#ff7777")

# 启动脚本，新开线程运行主循环
def start_bot():
    global running
    with lock:
        if running:
            return
        running = True
    Thread(target=bot_loop, daemon=True).start()

# 停止脚本标记
def stop_bot():
    global running
    with lock:
        running = False
    log("📌 点击结束按钮，脚本停止")

# 悬浮提示：显示说明文本
def show_tip(event):
    if root is None or tip is None:
        return
    x = root.winfo_x() + event.x_root - root.winfo_x()
    y = root.winfo_y() + event.y_root - root.winfo_y() + 25
    tip.geometry(f"+{x}+{y}")
    tip.deiconify()

# 悬浮提示：隐藏说明文本
def hide_tip(event):
    if tip is not None:
        tip.withdraw()

# 构建tk界面
def main():
    global root, label_var, status_var, status_label, end_limit_var, log_text, tip
    root = tk.Tk()
    root.title("TFT-AutoBot")
    root.geometry("320x520")
    root.configure(bg="#1e1e1e")
    label_var = tk.StringVar(value="当前运行第几局：0")
    status_var = tk.StringVar(value="已停止")
    end_limit_var = tk.StringVar(value="设置结束局数：未设置")
    top_wrap = tk.Frame(root, bg="#1e1e1e")
    top_wrap.pack(fill="x", pady=12)
    # 第0行：说明按钮靠右
    help_btn = tk.Button(top_wrap, text="说明", width=5, bg="#333333", fg="white", font=("Microsoft YaHei", 9, "bold"))
    help_btn.grid(row=0, column=1, sticky="e", padx=12)
    top_wrap.columnconfigure(0, weight=1)
    # 第1行：当前运行第几局 整行居中
    count_label = tk.Label(top_wrap, textvariable=label_var, font=("Microsoft YaHei", 15, "bold"), bg="#1e1e1e", fg="#eeeeee")
    count_label.grid(row=1, column=0, columnspan=2, pady=4)
    # 第2行：状态文字
    status_label = tk.Label(top_wrap, textvariable=status_var, font=("Microsoft YaHei", 12), bg="#1e1e1e", fg="#ff7777")
    status_label.grid(row=2, column=0, columnspan=2, pady=4)
    tip = tk.Toplevel(root)
    tip.overrideredirect(True)
    tip.configure(bg="#2a2a2a")
    tip.withdraw()
    tip_text = tk.Label(tip, text="1、系统显示缩放设置为100%\n2、以管理员身份运行\n3、云顶客户端窗口尺寸设置为1280*720\n4、云顶客户端首页点击开始",
                        bg="#2a2a2a", fg="#eeeeee", font=("Microsoft YaHei", 10), justify="left")
    tip_text.pack(padx=10, pady=10)
    help_btn.bind("<Enter>", show_tip)
    help_btn.bind("<Leave>", hide_tip)
    set_frame = tk.Frame(root, bg="#1e1e1e")
    set_frame.pack(pady=4)
    tk.Label(set_frame, text="结束局数(1-100)：", bg="#1e1e1e", fg="#cccccc", font=("Microsoft YaHei", 10)).grid(row=0, column=0, padx=4)
    entry = tk.Entry(set_frame, width=6, bg="#111111", fg="#dddddd", insertbackground="#dddddd", font=("Consolas", 10))
    entry.grid(row=0, column=1, padx=4)
    tk.Button(set_frame, text="设置", width=6, command=lambda: set_end_limit(entry.get()),
              bg="#444444", fg="white", font=("Microsoft YaHei", 9, "bold")).grid(row=0, column=2, padx=4)
    status_line = tk.Frame(root, bg="#1e1e1e")
    status_line.pack(pady=2)
    tk.Label(status_line, textvariable=end_limit_var, bg="#1e1e1e", fg="#88ccff", font=("Microsoft YaHei", 10)).pack()
    btn_frame = tk.Frame(root, bg="#1e1e1e")
    btn_frame.pack(pady=6)
    btn_start = tk.Button(btn_frame, text="开始", width=9, command=start_bot, bg="#28a745", fg="white", font=("Microsoft YaHei", 10, "bold"))
    btn_start.grid(row=0, column=0, padx=6)
    btn_stop = tk.Button(btn_frame, text="结束", width=9, command=stop_bot, bg="#dc3545", fg="white", font=("Microsoft YaHei", 10, "bold"))
    btn_stop.grid(row=0, column=1, padx=6)
    btn_clear = tk.Button(btn_frame, text="清空日志", width=9, command=clear_log, bg="#444444", fg="white", font=("Microsoft YaHei", 9, "bold"))
    btn_clear.grid(row=0, column=2, padx=6)
    log_title = tk.Label(root, text="运行日志", bg="#1e1e1e", fg="#cccccc", font=("Microsoft YaHei", 10))
    log_title.pack(anchor="w", padx=12, pady=(10, 2))
    log_text = scrolledtext.ScrolledText(root, wrap=tk.WORD, height=16, bg="#111111", fg="#dddddd", font=("Consolas", 9))
    log_text.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
    root.mainloop()

if __name__ == "__main__":
    main()
