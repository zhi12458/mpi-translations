# 教學製作與驗證

從 distribution 目錄執行。以全新的私有目錄 D 保存所有素材和輸出。先依維護手冊建置，檢查 test/dist/build-info.json 與安裝器。正式製作前應另行驗證實際下載檔。純離線測試時，將本地候選安裝器複製到 test/fetched.py，test/installer.url 只填入具有 /raw/ 路徑的 Gist 示範網址。這些測試用指南不可對外發送。

## 快速指南和示意版

使用 Python 3.12、Chrome 和可從 Node.js 載入的 Playwright。安裝依賴時使用獨立環境。指定 D 的絕對路徑。

```sh
export D=/path/to/private-build
python make_guide.py "$D"
node tutorial/record.cjs "$D" --guide-only
pdfinfo "$D/delivery/快速上手.pdf"
```

確認複製的提示詞及口令、390 像素版面和一頁 A4。示意版另需 macOS 的 Meijia 語音、FFmpeg 及 ffprobe。將使用假值的密碼視窗截圖及公開樣本預覽分別放到 media/dialog.png、article.png、handout.png 和 slides.png。不要錄入真實金鑰或私人原稿。

```sh
python tutorial/voice.py "$D"
node tutorial/record.cjs "$D"
python tutorial/encode.py "$D"
```

旁白與畫面取自 script.txt 和 player.html。確認所有場景的字幕、按鈕和樣本均無截斷，兩段影片可完整解碼。此操作不會上傳影片。

## 實錄版

在獨立的 macOS 測試帳戶安裝 Codex CLI、Fontconfig、PingFang TC 及 Swift 編譯工具。在測試用 Python 虛擬環境安裝 app/requirements.txt、pexpect 和 pyte。設定 MPI_TUTORIAL_ROOT 指向 D/test 下本次 ZIP 解開的獨立安裝目錄，目錄中須有 install.py。先核對安裝器、清單和各檔案雜湊。錄製一律使用 media/demo.html，公開播放前另查所有私人路徑、下載連結與憑證。

- 以 check_formats.py 產生 D/test/online-qa/公開練習，將四份「正念」原稿複製至 D/實錄素材/site/練習原稿。執行 `python tutorial-real/session.py classify` 可單獨驗證四類辨識。
- 只有取得公開樣本測試授權後，才可執行 `python tutorial-real/proof.py --confirm-public-smoke`。此步會使用金鑰和兩次模型額度，寫入測試版本與其 acceptance-user 入口。更換 HOME 不能隔離系統鑰匙圈。使用測試帳戶和測試憑證。
- 執行 session.py 及 selectfile.py 錄製狀態檢查、貼上和選檔。逐一核對 D/實錄素材/raw 中的記錄，若 CLI 介面改版，須重查選檔和剪輯時間。
- 建立 D/實錄版。將公用樣本的 PPT 對照、PPT 英文、文章對照、文章英文、輔材對照、輔材英文預覽依序命名為 D/實錄素材/1.png 至 6.png。用 gallery.py 建立譯稿範例頁。使用 reader.swift 的「網頁路徑、輸出目錄、可選頁號」參數保存畫面。raw/guide 需要至少 11 張 JPG，raw/sample 至少 5 張，raw/page2 至 raw/page6 各至少 1 張。film.swift 是 macOS 15 以上的選用視窗錄製器，須另行取得螢幕錄製權限。
- 依序執行 sound.py、edit.py，逐頁檢查字幕與指示位置。影片只說明該次實測的環境，不能替代其他平台與翻譯審校驗收。
