# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Translations of the on-screen text.

The keys are the English texts used in the code; the values are
``(Japanese, Taiwanese Mandarin)``. English is shown as written in the code.

After adding or changing a text, run ``tests/test_i18n.py``: it reports
missing and unused entries and placeholders that differ.
"""

#: English text -> (Japanese, Taiwanese Mandarin).
T = {
    # ---- Judgement and statistics
    "No data": ("データ不足", "資料不足"),
    "Unstable": ("不安定", "不穩定"),
    "Stable": ("安定", "穩定"),
    "Steady": ("定常", "穩態"),
    "Points": ("点数", "點數"),
    "Mean": ("平均", "平均"),
    "Median": ("中央値", "中位數"),
    "Std. deviation": ("標準偏差", "標準差"),
    "Min": ("最小", "最小值"),
    "Max": ("最大", "最大值"),
    "Range (max − min)": ("範囲（最大−最小）", "全距（最大−最小）"),
    "Std. error of mean": ("平均の標準誤差", "平均值標準誤差"),
    "Slope (/min)": ("傾き（/分）", "斜率（/分）"),
    ", ": ("、", "、"),

    # ---- Buffers
    "Oxalate": ("シュウ酸塩", "草酸鹽"),
    "Phthalate": ("フタル酸塩", "鄰苯二甲酸鹽"),
    "Neutral phosphate": ("中性りん酸塩", "中性磷酸鹽"),
    "Borate": ("ほう酸塩", "硼酸鹽"),
    "Carbonate": ("炭酸塩", "碳酸鹽"),
    "Calcium hydroxide": ("水酸化カルシウム", "氫氧化鈣"),
    "Phosphate (technical)": ("りん酸塩（テクニカル）", "磷酸鹽（工業級）"),
    "JIS / NIST, 3 points (4.01, 6.86, 9.18)": ("JIS / NIST 3 点（4.01・6.86・9.18）", "JIS / NIST 3 點（4.01、6.86、9.18）"),
    "JIS / NIST, all 6 (1.68–12.45)": ("JIS / NIST 全 6 種（1.68〜12.45）", "JIS / NIST 全 6 種（1.68～12.45）"),
    "US, 3 points (4.01, 7.00, 10.01)": ("米国式 3 点（4.01・7.00・10.01）", "美式 3 點（4.01、7.00、10.01）"),
    "DIN 19267 (1.09, 4.65, 6.79, 9.23, 12.75)": (
        "DIN 19267（1.09・4.65・6.79・9.23・12.75）",
        "DIN 19267（1.09、4.65、6.79、9.23、12.75）"),

    # ---- Calibration window
    "pH calibration": ("pH 校正", "pH 校正"),
    "Calibration": ("校正", "校正"),
    "Buffers": ("校正液", "校正液"),
    "History": ("履歴", "歷史紀錄"),
    "Always on top": ("いつも手前に表示", "永遠顯示在最上層"),
    "Current values": ("今の値", "目前數值"),
    "Favourite buffers (put the electrode in the buffer, then press)": (
        "お気に入りの校正液（電極を校正液につけてから押す）",
        "常用校正液（將電極放入校正液後再按）"),
    "Load as favourites": ("お気に入りに読み込む", "載入為常用"),
    "Replaces the favourites with the buffers of this set": ("お気に入りを、このセットの校正液に置き換えます", "以這一組校正液取代常用清單"),
    "Buffer with any pH": ("任意の pH の校正液", "任意 pH 的校正液"),
    "Name (optional)": ("名前（省略可）", "名稱（可省略）"),
    "Start measuring this buffer": ("この校正液で測定開始", "用此校正液開始量測"),
    "A custom pH is not corrected for temperature. Enter the value at the measuring temperature.": (
        "任意の pH は温度による補正をしません。測るときの温度での値を入れてください。",
        "任意 pH 不做溫度修正，請輸入量測溫度下的數值。"),
    "Measurement": ("測定", "量測"),
    "Press a buffer button to start measuring here.": ("校正液のボタンを押すと、ここで測定が始まります。", "按下校正液按鈕後，會在這裡開始量測。"),
    "Accept now": ("今の値で確定", "以目前數值確定"),
    "Takes the recent value (mean over the judgement window) without waiting for stability": (
        "安定を待たずに、直近の値（判定の区間の平均）で取り込みます",
        "不等待穩定，直接採用最近的數值（判定區間的平均）"),
    "This calibration (measured points)": ("今回の校正（測った点）", "本次校正（已量測的點）"),
    "Delete selected point": ("選んだ点を消す", "刪除選取的點"),
    "Delete all": ("すべて消す", "全部刪除"),
    "Use this calibration (save and apply to recording)": ("この校正を使う（保存して記録に反映）", "使用此校正（儲存並套用到記錄）"),
    "For buffers with a table, the pH at the measuring temperature is taken from the table (the tables below show "
    "the value at the current temperature). The tables are typical values. If the table on the bottle differs, "
    "enter the bottle's value as a custom pH.": (
        "表のある校正液は、測ったときの温度での pH を表から求めて使います（下の表は今の温度での値）。表の値は代表値です。瓶のラベルの表と違うときは、ラベルの値を「任意の pH」で入れてください。",
        "有對照表的校正液，會依量測時的溫度由表求出 pH（下表為目前溫度下的值）。表中為代表值；若與瓶身標籤的表不同，請以「任意 pH」輸入標籤上的數值。"),
    "Favourites order": ("お気に入りの並び", "常用清單的順序"),
    "When there is no temperature": ("温度がないとき", "沒有溫度時"),
    "Use this calibration again": ("この校正をもう一度使う", "再次使用此校正"),
    "Back to theory (no calibration)": ("理論値（校正なし）に戻す", "回到理論值（未校正）"),
    "Save history as CSV…": ("履歴を CSV に保存…", "將歷史紀錄存成 CSV…"),
    "Calibration in use: theory (slope 100 %, 0 mV at pH 7). Not calibrated yet.": (
        "使用中の校正：理論値（傾き 100 %、pH 7 で 0 mV）。まだ校正していません。",
        "使用中的校正：理論值（斜率 100 %，pH 7 為 0 mV）。尚未校正。"),
    "Calibration in use: {when} ({n} points, slope {pct} %, {e0} mV at pH 7)": (
        "使用中の校正：{when}（{n} 点、傾き {pct} %、pH 7 の電圧 {e0} mV）",
        "使用中的校正：{when}（{n} 點，斜率 {pct} %，pH 7 電壓 {e0} mV）"),
    "Remove from favourites": ("お気に入りから外す", "從常用移除"),
    "Measuring {buf}. The value is taken automatically when the voltage is stable.": (
        "{buf} を測定中。電圧が安定すると自動で取り込みます。",
        "正在量測 {buf}。電壓穩定後會自動採用。"),
    "Waiting for enough data…": ("値がそろうまで待っています…", "等待資料累積中…"),
    "Measurement cancelled.": ("測定を中止しました。", "已中止量測。"),
    "Stable {s} / {need} s": ("安定 {s} / {need} 秒", "穩定 {s} / {need} 秒"),
    "{buf} taken ({how}). Rinse the electrode and go to the next buffer.": (
        "{buf} を取り込みました（{how}）。電極を洗って、次の校正液へ。",
        "已採用 {buf}（{how}）。請清洗電極，再換下一個校正液。"),
    "Slope {k} mV/pH (at 25 °C, {pct} % of theory)": (
        "傾き {k} mV/pH（25 ℃換算、理論値の {pct} %）",
        "斜率 {k} mV/pH（換算至 25 ℃，理論值的 {pct} %）"),
    "Voltage at pH 7 (asymmetry potential) {e0} mV": ("pH 7 の電圧（不斉電位） {e0} mV", "pH 7 電壓（不對稱電位） {e0} mV"),
    "Calibrated: {t}": ("校正した日時: {t}", "校正時間：{t}"),
    "Slope: {k} mV/pH ({pct} %)   voltage at pH 7: {e0} mV": (
        "傾き: {k} mV/pH（{pct} %）   pH 7 の電圧: {e0} mV",
        "斜率：{k} mV/pH（{pct} %）   pH 7 電壓：{e0} mV"),
    "Temperature used when none: {t} °C": ("温度がないときの温度: {t} ℃", "沒有溫度時使用：{t} ℃"),
    "Buffer            pH(T)    E mV      T °C     scatter mV   error pH": (
        "校正液            pH(T)    電圧 mV   温度 ℃   ばらつき mV  ずれ pH",
        "校正液            pH(T)    電壓 mV   溫度 ℃   離散 mV      偏差 pH"),
    "Save calibration history": ("校正の履歴を保存", "儲存校正歷史紀錄"),
    "pH (no temp. compensation)": ("pH（温度補正なし）", "pH（無溫度補償）"),
    "pH (temp. compensated)": ("pH（温度補正あり）", "pH（有溫度補償）"),
    "Voltage": ("電圧", "電壓"),
    "Temperature": ("温度", "溫度"),
    "Set": ("セット", "組合"),
    "Buffer pH": ("校正液の pH", "校正液 pH"),
    "Voltage [mV]": ("電圧 [mV]", "電壓 [mV]"),
    "Temp. [°C]": ("温度 [°C]", "溫度 [°C]"),
    "Scatter [mV]": ("ばらつき [mV]", "離散 [mV]"),
    "Error [pH]": ("各点のずれ [pH]", "各點偏差 [pH]"),
    "Time": ("時刻", "時間"),
    "Make favourites (replace)": ("お気に入りにする（置き換え）", "設為常用（取代）"),
    "Add to favourites": ("お気に入りに追加", "加入常用"),
    "Up": ("上へ", "上移"),
    "Down": ("下へ", "下移"),
    "Remove": ("外す", "移除"),
    "Temperature to use when the thermistor gives no value": ("サーミスタの値がないときに使う温度", "熱敏電阻沒有數值時使用的溫度"),
    "Calibrated": ("校正した日時", "校正時間"),
    "Age": ("経過", "經過"),
    "Slope [%]": ("傾き [%]", "斜率 [%]"),
    "E at pH 7 [mV]": ("pH 7 の電圧 [mV]", "pH 7 電壓 [mV]"),
    "In use": ("使用中", "使用中"),
    "Recording stopped, so the measurement was cancelled.": ("記録が止まったので、測定を中止しました。", "記錄已停止，因此中止量測。"),
    "No temperature ({t} °C is used for compensation)": ("温度がありません（補正には {t} ℃を使います）", "沒有溫度（補償時使用 {t} ℃）"),
    "Not recording. Start recording to see the current values here.": (
        "記録していません。記録を始めると、ここに今の値が出ます。",
        "目前沒有記錄。開始記錄後，這裡會顯示目前數值。"),
    "— {ago} ago": ("― {ago} 前", "― {ago} 前"),
    "No favourites. Load a set or add a custom pH.": (
        "お気に入りがありません。セットを読み込むか、任意の pH で登録してください。",
        "沒有常用校正液。請載入一組，或以任意 pH 登錄。"),
    "pH {ph} at {t} °C": ("{t} ℃で pH {ph}", "{t} ℃ 時 pH {ph}"),
    "no temp. correction": ("温度補正なし", "無溫度修正"),
    "Start recording first (calibration needs live values).": ("先に記録を始めてください（校正には今の値が要ります）。", "請先開始記錄（校正需要即時數值）。"),
    "Measure one or more buffers to see the result here.": ("校正液を 1 つ以上測ると、ここに結果が出ます。", "量測一個以上的校正液後，結果會顯示在這裡。"),
    "Largest error {m} pH": ("各点のずれ 最大 {m} pH", "各點偏差 最大 {m} pH"),
    "The slope is outside 95–102 %. Check the electrode and the buffers.": (
        "傾きが 95〜102 % の外です。電極の状態や校正液を確かめてください。",
        "斜率不在 95～102 % 範圍內，請檢查電極狀態與校正液。"),
    "The voltage at pH 7 is beyond ±30 mV.": ("pH 7 の電圧が ±30 mV を超えています。", "pH 7 電壓超過 ±30 mV。"),
    "Points marked * are outside the temperature range of the buffer table (the end value was used).": (
        "* の点は、温度が校正液の表の範囲外です（表の端の値を使いました）。",
        "標 * 的點，溫度超出校正液對照表的範圍（使用表的端點值）。"),
    "The slope is {pct} % of theory. Use this calibration?": (
        "傾きが理論値の {pct} % です。この校正を使いますか？",
        "斜率為理論值的 {pct} %。要使用此校正嗎？"),
    "Use": ("使う", "使用"),
    "No calibration history yet.": ("まだ校正の履歴がありません。", "尚無校正歷史紀錄。"),
    "Used again: {t}": ("もう一度使った日時: {t}", "再次使用時間：{t}"),
    "pH at 25 °C": ("25 ℃の pH", "25 ℃ 的 pH"),
    "pH at current temp.": ("今の温度での pH", "目前溫度的 pH"),
    "Table range": ("表の温度", "對照表溫度"),
    "No data arriving": ("データが来ていません", "沒有收到資料"),
    "(outside table)": ("（表の範囲外）", "（超出對照表）"),
    "{ago} ago": ("{ago} 前", "{ago} 前"),
    "automatic": ("自動", "自動"),
    "manual": ("手動", "手動"),
    "(manual)": ("（手動）", "（手動）"),

    # ---- Quantities and graphs
    "pH no comp.": ("pH 補正なし", "pH 無補償"),
    "pH comp.": ("pH 補正あり", "pH 有補償"),
    "Thermistor": ("サーミスタ", "熱敏電阻"),
    "Voltage E": ("電圧 E", "電壓 E"),
    "Temperature T": ("温度 T", "溫度 T"),
    "Thermistor resistance": ("サーミスタ抵抗", "熱敏電阻阻值"),
    "Voltage E [mV]": ("電圧 E [mV]", "電壓 E [mV]"),
    "Temperature T [°C]": ("温度 T [°C]", "溫度 T [°C]"),
    "Thermistor [Ω]": ("サーミスタ抵抗 [Ω]", "熱敏電阻 [Ω]"),

    # ---- Messages from the recording process
    "[Recording] {text}": ("[記録] {text}", "[記錄] {text}"),
    "[Recording] Opened {port}": ("[記録] {port} を開きました", "[記錄] 已開啟 {port}"),
    "Pico 2 not found": ("Pico 2 が見つかりません", "找不到 Pico 2"),
    "[Recording] Stopped {path} ({rows} rows)": ("[記録] 停止 {path}（{rows} 行）", "[記錄] 已停止 {path}（{rows} 筆）"),
    "Calibration values are invalid and were not used (slope {k25} mV/pH)": (
        "校正の値がおかしいので使いません（傾き {k25} mV/pH）",
        "校正數值異常，不予使用（斜率 {k25} mV/pH）"),
    "[Calibration] Back to theory (no calibration)": ("[校正] 理論値（校正なし）に戻しました", "[校正] 已回到理論值（未校正）"),
    "[Calibration] Using calibration: slope {pct} %, {e0} mV at pH 7 ({n} points, {when})": (
        "[校正] 校正を使います：傾き {pct} %、pH 7 の電圧 {e0} mV（{n} 点、{when}）",
        "[校正] 使用校正：斜率 {pct} %，pH 7 電壓 {e0} mV（{n} 點，{when}）"),
    "Cannot write the file: {err}": ("ファイルに書けません: {err}", "無法寫入檔案：{err}"),
    "Pico 2 is not connected": ("Pico 2 がつながっていません", "Pico 2 未連接"),
    "Cannot open {port}: {err}": ("{port} を開けません: {err}", "無法開啟 {port}：{err}"),
    "[Calibration] Cannot save the calibration: {err}": ("[校正] 校正を保存できません: {err}", "[校正] 無法儲存校正：{err}"),
    "USB disconnected ({err}). Waiting for reconnection": ("USB が切れました（{err}）。つなぎ直しを待っています", "USB 已中斷（{err}）。等待重新連接"),
    "[Recording] Interval {interval} s, average": ("[記録] 間隔 {interval} 秒、平均", "[記錄] 間隔 {interval} 秒，平均"),
    "[Recording] Interval {interval} s, decimate": ("[記録] 間隔 {interval} 秒、間引き", "[記錄] 間隔 {interval} 秒，抽樣"),
    "[Recording] Started {path}": ("[記録] 開始 {path}", "[記錄] 開始 {path}"),
    "Already recording": ("すでに記録中です", "已在記錄中"),
    "Not recording, so Pico 2 is not connected": ("記録していないので Pico 2 につながっていません", "目前沒有記錄，因此未連接 Pico 2"),
    "That calibration is not in the history": ("その校正は履歴にありません", "歷史紀錄中沒有該校正"),
    "Unknown command: {cmd}": ("知らないコマンドです: {cmd}", "未知的指令：{cmd}"),

    # ---- Main window
    "1 min": ("1 分", "1 分鐘"),
    "5 min": ("5 分", "5 分鐘"),
    "10 min": ("10 分", "10 分鐘"),
    "30 min": ("30 分", "30 分鐘"),
    "1 h": ("1 時間", "1 小時"),
    "6 h": ("6 時間", "6 小時"),
    "24 h": ("24 時間", "24 小時"),
    "All": ("全体", "全部"),
    "{s} s": ("{s} 秒", "{s} 秒"),
    "{m} min": ("{m} 分", "{m} 分"),
    "Calibration: theory (not calibrated yet)": ("校正：理論値（まだ校正していません）", "校正：理論值（尚未校正）"),
    "View": ("表示", "顯示"),
    "Select range": ("範囲選択", "選取範圍"),
    "Shows a range on the graphs and its min, max, mean, median, standard deviation and more. Drag the edges or "
    "the middle to move it.": (
        "グラフに区間を出し、その区間の最小・最大・平均・中央値・標準偏差などを表示します。区間の端や中をドラッグして動かせます。",
        "在圖上顯示一個區間，並顯示其最小值、最大值、平均、中位數、標準差等。可拖曳區間兩端或中間移動。"),
    "⟲ Reset all": ("⟲ 全表示リセット", "⟲ 全部重設"),
    "Resets both axes and goes back to following the latest data": (
        "横軸・縦軸ともリセットして、最新に追従する表示に戻します",
        "重設橫軸與縱軸，回到跟隨最新資料的顯示"),
    "↔ Reset X": ("↔ 横軸リセット", "↔ 重設橫軸"),
    "Reset the X axis of all graphs (follow the latest)": ("すべてのグラフの横軸をリセット（最新に追従）", "重設所有圖的橫軸（跟隨最新）"),
    "↕ Reset Y": ("↕ 縦軸リセット", "↕ 重設縱軸"),
    "Reset the Y axis of all graphs (auto)": ("すべてのグラフの縦軸をリセット（自動）", "重設所有圖的縱軸（自動）"),
    "📂 Open folder": ("📂 フォルダーを開く", "📂 開啟資料夾"),
    "Copy path": ("パスをコピー", "複製路徑"),
    "Judge": ("判定", "判定"),
    "Change (steady → large change → steady)": ("変化（定常 → 大きな変化 → 定常）", "變化（穩態 → 大幅變化 → 穩態）"),
    "No large change yet": ("まだ大きな変化はありません", "尚無大幅變化"),
    "Range statistics": ("範囲の統計", "區間統計"),
    "Changes": ("変化の一覧", "變化列表"),
    "Judgement settings": ("判定の設定", "判定設定"),
    "Judgement ({ch})": ("判定（{ch}）", "判定（{ch}）"),
    "Change {k}: {dir} {delta} {u}. 10→90 % time {rise} s ({t10} → {t90}), fastest rate {rmax}. Steady confirmed "
    "at {ts}.": (
        "変化 {k}：{dir} {delta} {u}。10→90% の時間 {rise} 秒（{t10} → {t90}）、最大の速さ {rmax}。{ts} に定常を確認。",
        "變化 {k}：{dir} {delta} {u}。10→90% 時間 {rise} 秒（{t10} → {t90}），最大速率 {rmax}。{ts} 確認穩態。"),
    "Recording": ("記録", "記錄"),
    "Refresh": ("更新", "重新整理"),
    "Reload the list of serial ports": ("シリアルポートの一覧を読み直す", "重新讀取序列埠清單"),
    "Average (mean of the 0.1 s values)": ("平均（0.1 秒ごとの値の平均）", "平均（0.1 秒數值的平均）"),
    "Decimate (last value of each interval)": ("間引き（区間の最後の値）", "抽樣（區間最後一筆）"),
    "New file": ("新しいファイル", "新檔案"),
    "Keep recording and write from the next row into a new file": ("記録を続けたまま、次の行から新しいファイルに書く", "繼續記錄，從下一筆起寫入新檔案"),
    "Change folder…": ("保存先を変える…", "變更儲存位置…"),
    "pH calibration…": ("pH 校正…", "pH 校正…"),
    "Follow latest": ("最新に追従", "跟隨最新"),
    "Open file (viewer)…": ("ファイルを開く（ビューワー）…", "開啟檔案（檢視器）…"),
    "File": ("ファイル", "檔案"),
    "Open the current file in the viewer": ("今のファイルをビューワーで開く", "以檢視器開啟目前檔案"),
    "Open the data folder": ("保存先のフォルダーを開く", "開啟儲存資料夾"),
    "Exit": ("終了", "結束"),
    "On reopening, show the recording file from the start": ("開き直したとき、記録中のファイルを最初から表示する", "重新開啟時，從頭顯示記錄中的檔案"),
    "When unchecked, only values received after reopening are shown (opens fast even for large files)": (
        "外すと、開き直した後に届いた値だけを表示します（大きなファイルでも速く開けます）",
        "取消勾選時，只顯示重新開啟後收到的數值（大型檔案也能快速開啟）"),
    "Help": ("ヘルプ", "說明"),
    "How to use (opens in the browser)": ("使い方（ブラウザで開く）", "使用說明（以瀏覽器開啟）"),
    "No data to show yet": ("表示するデータがまだありません", "尚無可顯示的資料"),
    "Connecting to the recording process…": ("記録プロセスに接続しています…", "正在連接記錄程序…"),
    "Data folder": ("保存先のフォルダー", "儲存資料夾"),
    "Auto (find Pico 2)": ("自動（Pico 2 を探す）", "自動（尋找 Pico 2）"),
    "Recording process PID {pid}": ("記録プロセス PID {pid}", "記錄程序 PID {pid}"),
    "File:": ("ファイル:", "檔案："),
    "Open…": ("開く…", "開啟…"),
    "Reload": ("読み直す", "重新讀取"),
    "For a file being recorded, reloads up to now": ("記録中のファイルなら、その時点までを読み直します", "若為記錄中的檔案，重新讀取到目前為止"),
    "(no file)": ("（ファイルなし）", "（沒有檔案）"),
    "Open a recorded file": ("記録したファイルを開く", "開啟已記錄的檔案"),
    "CSV / logs (*.csv *.log *.txt);;All (*)": (
        "CSV・ログ (*.csv *.log *.txt);;すべて (*)",
        "CSV／記錄檔 (*.csv *.log *.txt);;全部 (*)"),
    "Firmware output (time estimated from the file's modified time; pH computed without calibration)": (
        "ファームウェアの出力（時刻はファイルの更新時刻からの推定。pH は校正なしで計算）",
        "韌體輸出（時間由檔案修改時間推算；pH 以未校正計算）"),
    "Quantity to judge": ("判定する量", "判定項目"),
    "Latest values": ("最新の値", "最新數值"),
    "Last values": ("最後の値", "最後數值"),
    "Pico 2 / recording log": ("Pico 2・記録のログ", "Pico 2・記錄日誌"),
    "File notes": ("ファイルのメモ", "檔案備註"),
    "Judgement at the right edge of the range ({t})": ("選んだ区間の右端（{t}）の判定", "選取區間右端（{t}）的判定"),
    "Slope {sl} {u}/min    scatter σ {sd} {u}": ("傾き {sl} {u}/分    ばらつき σ {sd} {u}", "斜率 {sl} {u}/分    離散 σ {sd} {u}"),
    "Waiting for steady state": ("定常を待っています", "等待穩態"),
    "Changing (left steady state at {t}). Now {cur} {u}, {dev} {u} from before. The rate shown is the current slope.": (
        "変化中（{t} に定常から外れました）。今 {cur} {u}、変化前との差 {dev} {u}。変化速度は今の傾き。",
        "變化中（{t} 離開穩態）。目前 {cur} {u}，與變化前相差 {dev} {u}。速率為目前斜率。"),
    "pH logger (9618S direct)": ("pH ロガー（9618S 直接測定）", "pH 記錄器（9618S 直接量測）"),
    "Recording to:": ("保存中のファイル:", "記錄中的檔案："),
    "Stop recording": ("記録の停止", "停止記錄"),
    "Stop recording?": ("記録を止めますか？", "要停止記錄嗎？"),
    "Stop": ("止める", "停止"),
    "Continue": ("続ける", "繼續"),
    "Not connected to the recording process": ("記録プロセスにつながっていません", "未連接記錄程序"),
    "[Window] Not connected to the recording process": ("[画面] 記録プロセスにつながっていません", "[畫面] 未連接記錄程序"),
    "■ Stop recording": ("■ 記録停止", "■ 停止記錄"),
    "● Start recording": ("● 記録開始", "● 開始記錄"),
    "[Window] Lost the connection to the recording process": ("[画面] 記録プロセスとの接続が切れました", "[畫面] 與記錄程序的連線中斷"),
    "[Window] The recording process (PID {pid}) is recording. Resuming the display.": (
        "[画面] 記録プロセス（PID {pid}）が記録中です。描画を再開します。",
        "[畫面] 記錄程序（PID {pid}）正在記錄。恢復繪圖。"),
    "[Window] Connected to the recording process (PID {pid}) (not recording).": (
        "[画面] 記録プロセス（PID {pid}）につながりました（記録はしていません）。",
        "[畫面] 已連接記錄程序（PID {pid}）（目前沒有記錄）。"),
    "[Window] Showing only values received after reopening.": ("[画面] 開き直した後に届いた値だけを表示します。", "[畫面] 只顯示重新開啟後收到的數值。"),
    "{rows} rows  {dur}": ("{rows} 行  {dur}", "{rows} 筆  {dur}"),
    "Stopped": ("停止中", "已停止"),
    "Viewer": ("ビューワー", "檢視器"),
    "Legacy file format (compensated / uncompensated pH computed without calibration)": (
        "旧形式のファイル（pH 補正あり・なしは校正なしで計算）",
        "舊格式檔案（有／無補償的 pH 以未校正計算）"),
    "Interval {iv} s, {mode}": ("間隔 {iv} 秒、{mode}", "間隔 {iv} 秒，{mode}"),
    "{n} rows": ("{n} 行", "{n} 筆"),
    "Before": ("変化前", "變化前"),
    "Rate": ("変化速度", "變化速率"),
    "After": ("変化後", "變化後"),
    "Last file:": ("前回のファイル:", "上次的檔案："),
    "Data folder:": ("保存先フォルダー:", "儲存資料夾："),
    "The new folder is used from the next recording (the current one keeps its file until stopped)": (
        "保存先は次の記録から使います（今の記録は止めるまで同じファイル）",
        "新的儲存位置從下次記錄開始使用（目前的記錄在停止前仍寫入同一檔案）"),
    "[Window] The recording process had stopped; restarting the recording (new file)": (
        "[画面] 記録プロセスが止まっていたので、記録を再開します（新しいファイル）",
        "[畫面] 記錄程序已停止，重新開始記錄（新檔案）"),
    "[Window] Cannot read the recording file: {err}": ("[画面] 記録中のファイルを読めません: {err}", "[畫面] 無法讀取記錄中的檔案：{err}"),
    "Last {rows} rows": ("前回 {rows} 行", "上次 {rows} 筆"),
    "Recording is in progress. What do you want to do?": ("記録中です。どうしますか？", "正在記錄中。要怎麼做？"),
    "With \"Close the window only\", recording continues in the background. Start pH-Tracy again (start_logger) to "
    "find the recording process and resume the display.": (
        "「画面だけ閉じる」を選ぶと、記録は裏で続きます。pH-Tracy をもう一度起動すると（start_logger）、記録プロセスを見つけて描画を再開します。",
        "選擇「只關閉畫面」時，記錄會在背景繼續。再次啟動 pH-Tracy（start_logger），會找到記錄程序並恢復繪圖。"),
    "Close the window only (keep recording)": ("画面だけ閉じる（記録は続ける）", "只關閉畫面（繼續記錄）"),
    "Stop recording and close": ("記録を止めて閉じる", "停止記錄並關閉"),
    "Cancel": ("キャンセル", "取消"),
    "Cannot open": ("開けません", "無法開啟"),
    "Calibrations in this file: {n} (listed in the log tab)": ("このファイルの校正: {n} 回（ログのタブに一覧）", "此檔案的校正：{n} 次（列於日誌分頁）"),
    "Calibrations in this file: none": ("このファイルの校正: 記録なし", "此檔案的校正：無紀錄"),
    "Port": ("ポート", "連接埠"),
    "Interval": ("記録の間隔", "記錄間隔"),
    "Mode": ("方式", "方式"),
    "Lost the recording process. Reconnecting…": ("記録プロセスとの接続が切れました。つなぎ直しています…", "與記錄程序的連線中斷，正在重新連接…"),
    "Simulated data (try without a Pico)": ("模擬データ（Pico なしで試す）", "模擬資料（不接 Pico 試用）"),
    "● Recording": ("● 記録中", "● 記錄中"),
    "Internal window error (recording is not affected; see logs/gui.log): {err}": (
        "画面の内部エラー（記録には影響しません。logs/gui.log）: {err}",
        "畫面內部錯誤（不影響記錄；請看 logs/gui.log）：{err}"),
    "Receiving ({port})": ("受信中（{port}）", "接收中（{port}）"),
    "Pico 2 not connected": ("Pico 2 につながっていません", "未連接 Pico 2"),
    "decimate": ("間引き", "抽樣"),
    "[Recording] File {path}": ("[記録] ファイル {path}", "[記錄] 檔案 {path}"),
    "[Error] {text}": ("[エラー] {text}", "[錯誤] {text}"),
    "No temperature": ("温度なし", "沒有溫度"),
    "No pH": ("pH なし", "沒有 pH"),
    "Command handled": ("コマンド処理", "已處理指令"),

    # ---- Widgets
    "{d} d {h} h": ("{d} 日 {h} 時間", "{d} 天 {h} 小時"),
    "{a} {u}/s ({b} {u}/min)": ("{a} {u}/s（{b} {u}/分）", "{a} {u}/s（{b} {u}/分）"),
    "No.": ("番号", "編號"),
    "Steady confirmed": ("定常を確認", "確認穩態"),
    "Direction": ("向き", "方向"),
    "Change": ("変化量", "變化量"),
    "Rate (10→90 %)": ("変化速度（10→90%）", "變化速率（10→90%）"),
    "Fastest rate": ("最大の速さ", "最大速率"),
    "10→90 % time": ("10→90% の時間", "10→90% 時間"),
    "10 % reached": ("10% 到達", "到達 10%"),
    "90 % reached": ("90% 到達", "到達 90%"),
    "{m} min {s} s": ("{m} 分 {s} 秒", "{m} 分 {s} 秒"),
    "{h} h {m} min": ("{h} 時間 {m} 分", "{h} 小時 {m} 分"),
    "rise": ("上昇", "上升"),
    "fall": ("下降", "下降"),
    "Change counted as large": ("大きな変化とみなす変化量", "視為大幅變化的變化量"),
    "A change of the steady value by this much or more is recorded as a change": (
        "定常の値がこれ以上変わったら「変化」として記録します",
        "穩態數值變化超過此值時，記錄為「變化」"),
    "↔ X": ("↔ 横", "↔ 橫"),
    "Reset the X axis (back to following the latest)": ("横軸をリセット（最新に追従する表示に戻す）", "重設橫軸（回到跟隨最新的顯示）"),
    "↕ Y": ("↕ 縦", "↕ 縱"),
    "Reset the Y axis of this graph (auto)": ("このグラフの縦軸をリセット（自動）", "重設此圖的縱軸（自動）"),
    "Copy table (for Excel)": ("表をコピー（Excel に貼れる形）", "複製表格（可貼到 Excel）"),
    "Choose a range with \"Select range\" above the graphs to see statistics here.": (
        "グラフの上の「範囲選択」で区間を選ぶと、ここに統計が出ます。",
        "以圖上方的「選取範圍」選擇區間後，這裡會顯示統計。"),
    "Range {t0} – {t1} ({dur}, {rows} rows)": ("区間 {t0} 〜 {t1}（{dur}、{rows} 行）", "區間 {t0} ～ {t1}（{dur}，{rows} 筆）"),
    "Copy list": ("一覧をコピー", "複製列表"),
    "Save as CSV…": ("CSV に保存…", "存成 CSV…"),
    "Left steady state": ("定常から外れた時刻", "離開穩態時間"),
    "Save the list of changes": ("変化の一覧を保存", "儲存變化列表"),
    "Apply (judge all data again)": ("適用（全データを判定し直す）", "套用（重新判定全部資料）"),
    "Defaults": ("初期値に戻す", "恢復預設值"),
    "Double-click a row to zoom the graph to that change.": ("行をダブルクリックすると、その変化をグラフに大きく出します。", "雙擊一列，即可在圖上放大該變化。"),
    "Command to Pico 2 (e.g. show, th 1 23.4)": ("Pico 2 へのコマンド（例：show、th 1 23.4）", "給 Pico 2 的指令（例：show、th 1 23.4）"),
    "Send": ("送る", "送出"),
    "Range": ("区間", "區間"),

    # ---- Calibration 2: temperature calibration, buffer health, calibration check
    "Suspected degradation: shifted by {deg} pH since it was made (health {h} %)": (
        "劣化の疑い：新しく作ってから {deg} pH ずれています（健全度 {h} %）",
        "疑似劣化：自配製以來偏移 {deg} pH（健全度 {h} %）"),
    "Not calibrated yet": ("まだ校正していません", "尚未校正"),
    "The measuring temperature ({lo}–{hi} °C) is far from the calibration temperature ({clo}–{chi} °C)": (
        "測っている温度（{lo}〜{hi} ℃）が、校正した温度（{clo}〜{chi} ℃）から離れています",
        "量測溫度（{lo}～{hi} ℃）與校正溫度（{clo}～{chi} ℃）相差太大"),
    "{days} days since the last calibration (limit {max} days)": (
        "前の校正から {days} 日たちました（目安 {max} 日）",
        "距上次校正已 {days} 天（建議 {max} 天）"),
    "The last calibration slope was {pct} %, outside 95–102 %": (
        "前の校正の傾きが {pct} % で、95〜102 % の外です",
        "上次校正的斜率為 {pct} %，不在 95～102 % 範圍內"),
    "{buf} health is {h} % (suspected degradation; making a fresh one is recommended)": (
        "{buf} の健全度が {h} % です（劣化の疑い。新しく作ることをすすめます）",
        "{buf} 的健全度為 {h} %（疑似劣化，建議重新配製）"),
    "The measured pH ({lo}–{hi}) is outside the calibrated range ({clo}–{chi})": (
        "測っている pH（{lo}〜{hi}）が、校正した範囲（{clo}〜{chi}）から外れています",
        "量測的 pH（{lo}～{hi}）超出校正範圍（{clo}～{chi}）"),
    "The measuring temperature varies by {span} °C. A temperature calibration makes it more accurate": (
        "測っている温度の幅が {span} ℃あります。温度校正をすると正確になります",
        "量測溫度的變化幅度為 {span} ℃。進行溫度校正會更準確"),
    "Suspected degradation. Use a freshly made buffer": ("劣化の疑い。新しく作った校正液を使ってください", "疑似劣化，請使用新配製的校正液"),
    "From the history, the voltage at pH 7 changes by {rate} mV per day. The reading has probably shifted by {err} "
    "pH since the last calibration": (
        "履歴から見ると、pH 7 の電圧が 1 日に {rate} mV ずつ変わっています。前の校正から {err} pH ずれている見込みです",
        "由歷史紀錄看，pH 7 電壓每天變化 {rate} mV。距上次校正預估已偏移 {err} pH"),
    "In the last calibration, {buf} gave an unusual value": ("前の校正で {buf} がいつもと違う値でした", "上次校正時，{buf} 的數值與平常不同"),
    "Measure at another temperature for the temperature calibration": ("温度校正のため、温度を変えて測る", "為溫度校正，改變溫度量測"),
    "The temperature range is only {span} °C, so a standard calibration was made (a temperature calibration needs "
    "{need} °C or more)": (
        "温度の幅が {span} ℃しかないので、標準の校正にしました（温度校正には {need} ℃以上の幅が要ります）",
        "溫度範圍只有 {span} ℃，因此改用標準校正（溫度校正需要 {need} ℃以上的範圍）"),
    "Only one buffer, so the slope of the last calibration (or theory) was used, and the voltage at pH 7 and its "
    "temperature coefficient were fitted": (
        "校正液が 1 種類なので、傾きは前の校正（または理論値）を使い、pH 7 の電圧とその温度係数を求めました",
        "只有一種校正液，因此斜率沿用上次校正（或理論值），只求 pH 7 電壓與其溫度係數"),
    "The slope's temperature coefficient is the theoretical one (Nernst)": (
        "傾きの温度係数は理論値（ネルンストの式）を使いました",
        "斜率的溫度係數使用理論值（能斯特方程式）"),
    "1-point calibration: the slope of the last calibration is kept; only the voltage at pH 7 is adjusted": (
        "1 点校正：傾きは前の校正の値を使い、pH 7 の電圧だけを合わせます",
        "1 點校正：斜率沿用上次校正，只調整 pH 7 的電壓"),
    "1-point calibration: the slope stays at theory (100 %); only the voltage at pH 7 is adjusted": (
        "1 点校正：傾きは理論値（100 %）のまま、pH 7 の電圧だけを合わせます",
        "1 點校正：斜率維持理論值（100 %），只調整 pH 7 的電壓"),
    "The slope's temperature coefficient was fitted too": ("傾きの温度係数も測った値を使いました", "斜率的溫度係數也使用量測值"),
    "Temperature / settings": ("温度・設定", "溫度・設定"),
    "Calibration check": ("校正の判定", "校正判定"),
    "Calibration method": ("校正の方式", "校正方式"),
    "Standard (one temperature)": ("標準（1 つの温度で測る）", "標準（在一個溫度量測）"),
    "Temperature calibration (also measure buffers at other temperatures)": (
        "温度校正（温度を変えた校正液も測る）",
        "溫度校正（也量測改變溫度的校正液）"),
    "In a temperature calibration, the same buffer can be measured several times at different temperatures (3 °C "
    "or more apart counts as another point). A range of 5 °C or more is needed. The temperature coefficient of the "
    "voltage at pH 7 (the isopotential point) is fitted too, so temperature compensation is more accurate when the "
    "measuring temperature changes a lot.": (
        "温度校正では、同じ校正液を温度を変えて何回か測れます（温度が 3 ℃以上違えば別の点）。温度の幅が 5 ℃以上要ります。pH 7 の電圧の温度係数（等電位点）も求めるので、測る温度が大きく変わるときの温度補正が正確になります。",
        "溫度校正時，同一校正液可在不同溫度量測多次（溫度相差 3 ℃以上視為另一點）。需要 5 ℃以上的溫度範圍。同時求出 pH 7 電壓的溫度係數（等電位點），因此量測溫度變化大時，溫度補償更準確。"),
    "Already made (same as last time)": ("作成済み（前回と同じ）", "已配製（與上次相同）"),
    "Freshly made": ("新しく作ったばかり", "剛配製的新品"),
    "Treated as a continuation of the last time in the degradation check": ("劣化の判定で、前回からの続きとして扱います", "劣化判定時，視為上次的延續"),
    "The degradation check restarts from this point (old bottles and wrong history no longer matter)": (
        "劣化の判定を、この点から始め直します（古い瓶や間違った履歴の影響を受けません）",
        "劣化判定從此點重新開始（不受舊瓶或錯誤歷史紀錄的影響）"),
    "Right-click to switch between freshly made and already made (same as last time)": (
        "右クリックで、新しく作ったばかりか、作成済み（前回と同じ）かを変えられます",
        "按右鍵可切換「剛配製的新品」或「已配製（與上次相同）」"),
    "Buffer status (from the history)": ("校正液の状態（履歴から）", "校正液狀態（由歷史紀錄）"),
    "Deviation: the pH this buffer reads with the electrode equation from the other buffers of the same "
    "calibration (those below pH 8, which change little in air), minus the table pH. Degradation: how the "
    "deviation has changed since the buffer was made (the trend is fitted without outliers). Health = 100 % × (1 − "
    "|degradation| ÷ replacement limit). Alkaline buffers absorb CO2 and shift low. When you make a fresh buffer, "
    "choose \"Freshly made\" when you measure it.": (
        "ずれ：同じ校正のほかの校正液（空気で変わりにくい pH 8 未満のもの）から求めた電極の式で、この校正液を読んだ pH − 表の pH。劣化：新しく作ったときからのずれの変化（外れ値は除いて傾向を求める）。健全度 = 100 % × (1 − |劣化| ÷ 交換の目安)。アルカリの校正液は CO2 を吸って低い側にずれます。校正液を新しく作ったら、測るときに「新しく作ったばかり」を選んでください。",
        "偏差：以同次校正中其他校正液（在空氣中不易變化、pH 8 以下者）求得的電極方程式讀取此校正液的 pH − 對照表 pH。劣化：自配製以來偏差的變化（排除離群值後求趨勢）。健全度 = 100 % × (1 − |劣化| ÷ 更換基準)。鹼性校正液會吸收 CO2 而偏低。重新配製校正液後，量測時請選擇「剛配製的新品」。"),
    "Thermistor calibration (how temperature is measured; saved in the Pico 2)": (
        "サーミスタの校正（温度の測り方。Pico 2 に保存）",
        "熱敏電阻校正（溫度量測方式；存於 Pico 2）"),
    "Put a thermometer and the electrode in the same water. When the reading is steady, enter "
    "the thermometer value and send it. Done at two temperatures 10 °C or more apart, the Pico 2 fits and saves "
    "the thermistor R25 and B. It uses the Pico 2's mean of the last 3 s. Replies appear in the log of the "
    "recording window.": (
        "温度計と電極を同じ水に入れ、値が落ち着いたら温度計の値を入れて送ります。10 ℃以上違う 2 つの温度で行うと、Pico 2 がサーミスタの R25 と B を求めて保存します。Pico 2 の直近 3 秒の平均を使います。返事は記録の画面のログに出ます。",
        "將溫度計與電極放入同一水中，數值穩定後輸入溫度計讀數並送出。在相差 10 ℃以上的兩個溫度進行後，Pico 2 會求出並儲存熱敏電阻的 R25 與 B。使用 Pico 2 最近 3 秒的平均。回覆顯示在記錄畫面的日誌中。"),
    "Show the Pico 2 settings (show)": ("Pico 2 の設定を見る（show）", "查看 Pico 2 設定（show）"),
    "Calibration check settings": ("校正の判定の設定", "校正判定設定"),
    "\"Calibration needed\" appears when: not calibrated yet; the validity period has passed; the drift of the "
    "voltage at pH 7 found from the history probably exceeds the allowed error; the last slope was outside 95–102 "
    "%; a buffer gave an unusual value; a buffer has degraded; the recently measured pH or temperature is outside "
    "the calibrated range.": (
        "次のときに「校正が必要」と出します：まだ校正していない、有効期間を過ぎた、履歴から求めた pH 7 の電圧の変化から許せるずれを超えた見込み、前の校正の傾きが 95〜102 % の外、いつもと違う校正液があった、校正液が劣化した、最近測っている pH や温度が校正した範囲から外れた。",
        "以下情況會顯示「需要校正」：尚未校正、超過有效期間、由歷史紀錄求得的 pH 7 電壓變化預估超過容許偏差、上次校正斜率不在 95～102 %、有數值異常的校正液、校正液已劣化、最近量測的 pH 或溫度超出校正範圍。"),
    "Use / don't use for the buffer check": ("校正液の判定に使う・使わない", "用於／不用於校正液判定"),
    "Removes a wrong calibration (for example, one made with a contaminated buffer) from the buffer degradation "
    "check. It stays in the history.": (
        "間違った校正（汚れた校正液を使ったなど）を、校正液の劣化の判定から外します。外しても履歴には残ります。",
        "將錯誤的校正（例如使用了被污染的校正液）排除於校正液劣化判定之外。排除後仍保留在歷史紀錄中。"),
    "Suspected degradation": ("劣化の疑い", "疑似劣化"),
    "{buf} may be degraded.": ("{buf} に劣化の疑いがあります。", "{buf} 疑似劣化。"),
    "Use (freshly made)": ("使用する（新しく作成したばかり）", "使用（剛配製的新品）"),
    "Use (already made, same as last time)": ("使用する（作成済みの前回と同じ）", "使用（已配製，與上次相同）"),
    "Don't use": ("使用しない", "不使用"),
    "Delete this point": ("この点を消す", "刪除此點"),
    "Health {h} %": ("健全度 {h} %", "健全度 {h} %"),
    "Temperature {lo}–{hi} °C": ("温度 {lo}〜{hi} ℃", "溫度 {lo}～{hi} ℃"),
    "This buffer is": ("この校正液は", "此校正液為"),
    "Buffer status": ("校正液の状態", "校正液狀態"),
    "Made on": ("新しく作った日", "配製日期"),
    "Count": ("回数", "次數"),
    "Outliers": ("外れ値", "離群值"),
    "Last deviation [pH]": ("最後のずれ [pH]", "最後偏差 [pH]"),
    "Degradation [pH]": ("劣化 [pH]", "劣化 [pH]"),
    "Rate [pH/week]": ("進み [pH/週]", "變化速度 [pH/週]"),
    "Until replacement": ("交換の目安まで", "距更換基準"),
    "Health": ("健全度", "健全度"),
    "Thermometer reading": ("温度計の値", "溫度計讀數"),
    "Send as 1st point (th 1)": ("1 点目として送る（th 1）", "送出為第 1 點（th 1）"),
    "Send as 2nd point (th 2)": ("2 点目として送る（th 2）", "送出為第 2 點（th 2）"),
    "Calibration validity": ("校正の有効期間", "校正有效期間"),
    " days": (" 日", " 天"),
    "Allowed error (from the predicted voltage drift)": ("許せるずれ（電圧の変化の予測から）", "容許偏差（由電壓變化預測）"),
    "Buffer replacement limit (degradation)": ("校正液の交換の目安（劣化）", "校正液更換基準（劣化）"),
    "Period used for the measuring range": ("測っている範囲を求める時間", "求量測範圍所用的時間"),
    " h": (" 時間", " 小時"),
    "Buffer check": ("校正液の判定", "校正液判定"),
    "Buffers to measure (press a button to start measuring that buffer)": (
        "測るとよい校正液（ボタンを押すと、その校正液の測定が始まります）",
        "建議量測的校正液（按下按鈕即開始量測該校正液）"),
    "The history may also be wrong. If the buffer is freshly made, the degradation check restarts from here.": (
        "履歴が間違っていることもあります。新しく作ったばかりの校正液なら、劣化の判定をここから始め直します。",
        "歷史紀錄也可能有誤。若為剛配製的校正液，劣化判定將從這裡重新開始。"),
    "(not enough other buffers to compare)": ("（比べる校正液が足りません）", "（可比較的校正液不足）"),
    "Not enough history ({n} more)": ("履歴が足りません（あと {n} 回）", "歷史紀錄不足（還需 {n} 次）"),
    "Unusual ({d} pH from the prediction)": ("いつもと違う（予測より {d} pH）", "與平常不同（比預測 {d} pH）"),
    "Temperature coefficient of the voltage at pH 7: {c1} mV/K (isopotential point pH {iso})": (
        "pH 7 の電圧の温度係数 {c1} mV/K（等電位点 pH {iso}）",
        "pH 7 電壓的溫度係數 {c1} mV/K（等電位點 pH {iso}）"),
    "Temperature coefficient of the slope: {kt} % of theory": ("傾きの温度係数：理論値の {kt} %", "斜率的溫度係數：理論值的 {kt} %"),
    "A buffer gave an unusual value. Use this calibration?": ("いつもと違う値の校正液があります。この校正を使いますか？", "有數值與平常不同的校正液。要使用此校正嗎？"),
    "Temperature calibration: temperature coefficient at pH 7 {c1} mV/K": (
        "温度校正：pH 7 の電圧の温度係数 {c1} mV/K",
        "溫度校正：pH 7 電壓的溫度係數 {c1} mV/K"),
    "This calibration is not used for the buffer check": ("この校正は、校正液の判定に使っていません", "此校正未用於校正液判定"),
    "Calibration needed": ("校正が必要です", "需要校正"),
    "Calibration is fine": ("校正は大丈夫です", "校正正常"),
    "A buffer of pH {v} or lower is needed (none in the history). For example: {ex}": (
        "pH {v} 以下の校正液が要ります（履歴にありません）。例：{ex}",
        "需要 pH {v} 以下的校正液（歷史紀錄中沒有）。例：{ex}"),
    "A buffer of pH {v} or higher is needed (none in the history). For example: {ex}": (
        "pH {v} 以上の校正液が要ります（履歴にありません）。例：{ex}",
        "需要 pH {v} 以上的校正液（歷史紀錄中沒有）。例：{ex}"),
    "possibly absorbed CO2": ("CO2 を吸った可能性", "可能吸收了 CO2"),
    "{buf} gave an unusual value. Measuring again with a freshly made buffer is recommended.": (
        "{buf} がいつもと違う値です。新しく作った校正液で測り直すことをすすめます。",
        "{buf} 的數值與平常不同。建議以新配製的校正液重新量測。"),
    "Not used": ("使わない", "不使用"),
    "[temperature calibration]": ("［温度校正］", "［溫度校正］"),
    "at {lo}–{hi} °C": ("{lo}〜{hi} ℃で", "於 {lo}～{hi} ℃"),
    "(measure at {lo}–{hi} °C)": ("（{lo}〜{hi} ℃で測ってください）", "（請於 {lo}～{hi} ℃量測）"),
    "{buf} was not used.": ("{buf} は使わないことにしました。", "已決定不使用 {buf}。"),
    "about {d} days": ("約 {d} 日", "約 {d} 天"),
    "not progressing": ("進んでいません", "沒有變化"),
    "(freshly made)": ("（新しく作った）", "（新配製）"),
    "(next calibration due in {left})": ("（次の校正の目安：あと {left}）", "（下次校正：還有 {left}）"),
    "freshly made": ("新しく作った", "新配製"),
    "same as last time": ("前回と同じ", "與上次相同"),
    "(used despite suspected degradation)": ("（劣化の疑いのまま使用）", "（疑似劣化仍使用）"),
    " (and {n} more)": ("（ほか {n} 件）", "（另有 {n} 項）"),
    "Calibrate pH in the \"pH calibration\" window (computed on the PC). The thermistor calibration (th) is done "
    "in the Pico 2.": (
        "pH の校正は「pH 校正」の窓で行います（PC で計算）。サーミスタの校正（th）は Pico 2 で行います。",
        "pH 校正請在「pH 校正」視窗進行（由 PC 計算）。熱敏電阻校正（th）在 Pico 2 進行。"),

    # ---- Judgement: stable band and seconds, predicted stable value, graph display
    "Within ±{b} {u} for {s} / {need} s": ("±{b} {u} に入って {s} / {need} 秒", "在 ±{b} {u} 內 {s} / {need} 秒"),
    "Predicted {v} {u}": ("予測 {v} {u}", "預測 {v} {u}"),
    "Predicted stable value {v} {u} (time constant {tau} s, about {s} s until within ±{b} {u}).": (
        "予測安定値 {v} {u}（時定数 {tau} 秒、±{b} {u} に入るまで約 {s} 秒）。",
        "預測穩定值 {v} {u}（時間常數 {tau} 秒，約 {s} 秒後進入 ±{b} {u}）。"),
    "Within ±{b} {u} for {s} s or more (slope {sl} {u}/min)": (
        "±{b} {u} に {s} 秒以上収まっています（傾き {sl} {u}/分）",
        "已在 ±{b} {u} 內 {s} 秒以上（斜率 {sl} {u}/分）"),
    "Time until stable": ("安定と判断するまでの時間", "判定穩定所需時間"),
    "When the value stays within the stable band for this many seconds, it is called steady (blue)": (
        "値が安定の幅に収まったまま、この秒数続いたら「定常」（青）にします",
        "數值在穩定範圍內持續此秒數後，判定為「穩態」（藍）"),
    "Stable band (±)": ("安定の幅（±）", "穩定範圍（±）"),
    "While the value is within this band (±), it is called stable (yellow)": (
        "値がこの幅（±）に収まっていれば「安定」（黄）とします",
        "數值在此範圍（±）內即為「穩定」（黃）"),
    "Moving average before the band check": ("幅を見る値の移動平均", "判定範圍前的移動平均"),
    "The value is averaged before the band check so that noise does not leave the band. Also used to find the "
    "change times and rate": (
        "雑音で幅から出ないように平均してから幅を見ます。変化の時刻と速さを求めるときにも使います",
        "先平均再判定範圍，避免雜訊造成超出範圍。也用於求變化時間與速率"),
    "Period for the slope and scatter display": ("傾き・ばらつきの表示に使う区間", "斜率與離散顯示所用的區間"),
    "A straight line is fitted to the values of this recent period to show the slope and scatter": (
        "直近この時間の値に直線を当てはめて、傾きとばらつきを表示します",
        "以最近這段時間的數值擬合直線，顯示斜率與離散"),
    "Equal heights": ("高さをそろえる", "高度一致"),
    "Drag the borders between the graphs to change their height ratio. This button makes them equal again.": (
        "グラフの境目をドラッグすると、高さの比率を変えられます。このボタンで同じ高さに戻します。",
        "拖曳圖與圖之間的分界可改變高度比例。按此按鈕恢復相同高度。"),
    "Blue: the value stayed within the stable band (±) for the time until stable (steady)\nYellow: the value is "
    "within the stable band, but not yet for that long (stable)\nRed: the value has left the stable band "
    "(changing)\nAfter a large change from blue back to blue, the values before and after and the rate are shown. "
    "While the value is changing, the value it will settle at (predicted stable value) is shown too.": (
        "青：値が安定の幅（±）に収まったまま、安定と判断するまでの時間が過ぎた（定常）\n黄：値が安定の幅に収まっているが、まだ時間に足りない（安定）\n赤：値が安定の幅から出た（変化している）\n青の状態から大きく変わり、また青になると、変化前・変化速度・変化後を出します。変化している間は、落ち着く値の予測（予測安定値）も出します。",
        "藍：數值在穩定範圍（±）內，持續達到判定穩定所需時間（穩態）\n黃：數值在穩定範圍內，但尚未達到所需時間（穩定）\n紅：數值超出穩定範圍（變化中）\n由藍燈大幅變化後再回到藍燈時，顯示變化前、變化速率與變化後。變化期間也會顯示預測的穩定值。"),
    "Steady (blue) after {s} s within ±{b} {u}": ("±{b} {u} に {s} 秒収まり続けたら定常（青）", "在 ±{b} {u} 內持續 {s} 秒即為穩態（藍）"),
    " s": (" 秒", " 秒"),
    "Show:": ("表示：", "顯示："),
    "Only {n} points in the time until stable. Make it at least 5 times the interval.": (
        "安定と判断するまでの時間に点が {n} 個しかありません。記録の間隔の 5 倍以上にしてください。",
        "判定穩定所需時間內只有 {n} 個點。請設為記錄間隔的 5 倍以上。"),
    "Seconds until stable": ("安定と判断するまで", "判定穩定所需"),
    "Stable band": ("安定の幅", "穩定範圍"),
    "Judgement strip": ("判定の帯", "判定色帶"),

    # ---- Latest values panel: the calibration in use
    "Calibrated pH": ("校正した pH", "已校正 pH"),
    "Calibrated on": ("校正日時", "校正日期時間"),
    "Shown in red when more than {max} days (the limit in the calibration check) have passed since the calibration": (
        "前の校正から {max} 日（校正の確認の目安）を過ぎると赤で表示します",
        "距上次校正超過 {max} 天（校正檢查的基準）時以紅色顯示"),
    "None (theoretical values)": ("なし（理論値）", "無（理論值）"),
    "{when} ({ago} ago)": ("{when}（{ago} 前）", "{when}（{ago} 前）"),
    "Calibration slope {pct} % ({n} points)": ("校正の傾き {pct} %（{n} 点）", "校正斜率 {pct} %（{n} 點）"),

    # ---- Capturing and applying a calibration, messages when no judgement is possible
    "This calibration cannot be used (slope {k} mV/pH is outside the usable range {lo}–{hi}). Check the measured "
    "points.": (
        "この校正は使えません（傾き {k} mV/pH は、使える範囲 {lo}〜{hi} の外です）。測定点を確かめてください。",
        "此校正無法使用（斜率 {k} mV/pH 超出可用範圍 {lo}〜{hi}）。請確認測定點。"),
    "Within the band, but still drifting slowly. Waiting for the slope to become small…": (
        "幅には収まりましたが、まだゆっくり動いています。傾きが小さくなるのを待っています…",
        "已進入範圍內，但仍在緩慢變化。等待斜率變小…"),
    "The calibration was not applied: {err} (the measured points are kept)": (
        "校正を使えませんでした：{err}（測定点は残してあります）",
        "校正未能套用：{err}（測定點已保留）"),
    "The recording process accepted the calibration. pH is computed with it from the next row.": (
        "校正を記録プロセスが受け取りました。次の行から、この校正で pH を計算します。",
        "記錄程序已接收校正。從下一列起以此校正計算 pH。"),
    "Calibration sent to the recording process. Waiting for confirmation…": (
        "校正を記録プロセスに送りました。受け取りの確認を待っています…",
        "已將校正送至記錄程序。等待確認中…"),
    "The buffers differ by only {span} pH, so the slope is not fitted (a difference of {need} or more is needed)": (
        "校正液の pH の差が {span} しかないので、傾きは求めません（{need} 以上の差が要ります）",
        "校正液的 pH 差只有 {span}，因此不求斜率（需要 {need} 以上的差）"),
    "Temperature calibration needs {need} or more points in which temperature and pH change separately (for "
    "example, 2–3 buffers at 25 °C and one buffer at other temperatures). The standard calibration was used": (
        "温度校正には、{need} 点以上で、温度と pH を別々に変えた点が要ります（例：25 ℃で 2〜3 種類の校正液と、1 種類を温度を変えて）。標準の校正にしました",
        "溫度校正需要 {need} 點以上，且溫度與 pH 須分別變化（例：25 ℃下 2〜3 種校正液，另以 1 種改變溫度）。已改用標準校正"),
    "The measured temperature coefficient of the slope ({pct} % of theory) is too far from theory, so the "
    "theoretical value was used": (
        "測った傾きの温度係数（理論値の {pct} %）は理論値から離れすぎているので、理論値を使いました",
        "測得的斜率溫度係數（理論值的 {pct} %）偏離理論值過大，因此使用理論值"),
    "Elapsed {el} s   within ±{b} mV for {s} s (taken at {need} s)   slope {sl} mV/min (taken at ±{lim} or less)": (
        "経過 {el} 秒   ±{b} mV に入って {s} 秒（{need} 秒で取り込み）   傾き {sl} mV/分（±{lim} 以下で取り込み）",
        "經過 {el} 秒   在 ±{b} mV 內 {s} 秒（{need} 秒時採用）   斜率 {sl} mV/分（±{lim} 以下時採用）"),
    "An error occurred while reading the data ({err}). Recording continues": (
        "記録の読み取りで誤りが起きました（{err}）。記録は続けます",
        "讀取資料時發生錯誤（{err}）。記錄將繼續"),
    "The recording interval ({dt} s) is too long for automatic capture. Shorten the interval or press \"Accept now\".": (
        "記録の間隔（{dt} 秒）が長いので、自動では取り込めません。間隔を短くするか、「今の値で確定」を押してください。",
        "記錄間隔（{dt} 秒）太長，無法自動採用。請縮短間隔，或按「以目前數值確定」。"),
    "The recording interval ({dt} s) is too long to judge. Set \"Seconds until stable\" to {need} s or more.": (
        "記録の間隔（{dt} 秒）が長くて判定できません。「安定と判断するまで」を {need} 秒以上にしてください。",
        "記錄間隔（{dt} 秒）太長，無法判定。請將「判定穩定所需」設為 {need} 秒以上。"),
    "No answer from the recording process": ("記録プロセスから返事がありません", "記錄程序沒有回應"),
}
