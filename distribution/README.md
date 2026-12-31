# MPI 中譯英工具維護手冊

這是給已有 Codex 的使用者使用的試用版。使用者只需開啟「開始使用.html」複製安裝提示詞。若瀏覽器限制複製，可開啟「安裝提示詞.txt」。請另行提供 DeepSeek 金鑰。金鑰只在本機的系統密碼框輸入。不要把金鑰或實際下載連結放入 Git、影片、回報截圖或共用記錄。

## 安裝與版本

- 安裝器採用標準 Python 3.11 至 3.14，建議 3.12。提示詞請 Codex 先處理 Python、Git、Pandoc、LibreOffice、字型及作業系統授權。安裝器建立獨立虛擬環境，順序核對檔案、準備依賴、建立輔材模板、驗證程式庫、執行公開測試、註冊使用者技能。網路須可連 GitHub、Python 套件站及 DeepSeek。防火牆、權限及下載問題應先排除，再執行同一提示詞。
- 程式放在使用者家目錄的 `.mpi-codex/versions/<套件摘要前16位>`。技能入口在 `.agents/skills/mpi-translate/SKILL.md`，包含正確的 Python 路徑。重開 Codex 對話後若未自動啟用，輸入 `$mpi-translate 幫我翻譯這份文件`。安裝器在建立虛擬環境前及寫入入口前檢查 .agents/skills、.codex/skills 和自訂 CODEX_HOME/skills。有其他來源的同名技能時會停止，原檔保留。註冊失敗時撤回本次憑證更換，將本版標為未就緒。
- 發行版使用者指定的 `mpi-omp-flex-v1` 採用可用的 OMP 執行檔，若無則依 GitHub 最新正式發行資訊下載平台二進位檔並核對 SHA-256。版本本身不作硬性門檻。OMP 更新後，須重新執行公開測試以刷新執行檔摘要。未通過的版本不能用於審校。
- DeepSeek 服務角色維持 Flash/high、Pro/max，檢查目錄、實際呼叫、角色與證據。原始 T1 程式和版本鎖保留不改。新證據只寫入當前版本的 `runtime/MPI_PROVIDER_CHECK.json` 和 `runtime/attempts`，不複用先前 READY。查詢狀態及送審前會重新核對版本、兩個程式庫及其診斷、兩個模型角色、故障注入及公開樣本報告。provider_ready 只代表這份安裝的驗證記錄有效，查詢狀態不讀取金鑰或即時測試連線。
- 安裝器不設定全域代理、不替換現有系統 OMP。首次公開測試用兩個標記請求並計入額度。重跑會再次使用額度。日常使用會發生額外審校費用。若升級時因舊金鑰無效而無法啟用，經使用者同意再次使用兩個公開樣本額度後，才在已核對的安裝命令加上 `--replace-key` 和 `--confirm-public-smoke`。
- 每個專案由絕對路徑和檔案系統識別碼界定，授權只涵蓋明確選取的原稿、譯文及所需結構。重新命名、移動、改換專案或擴大範圍時重新確認。紀錄存於 `.mpi-codex/consent`。請使用技能的 revoke 撤回。此檢查約束隨附的 DeepSeek 呼叫入口。Codex 本身仍依使用者帳戶及工作區政策處理內容。

## 已啟用後管理金鑰

從第 3 版起，可直接說「幫我更換 API Key」或「幫我檢查 API Key 是否有效」。多語種環境可指定「英語組」。更換會影響共用同一 T1 憑據的流程。金鑰只能在系統密碼框輸入。取消或核驗失敗會保留原設定。

目前安裝版的專用 Python 執行 `-I -X utf8 -B R/mpi_keys.py en deepseek --status` 可離線查看是否已設定。取得本次聯網同意後，將 `--status` 換成 `--check --confirm-online` 檢查有效性，或 `--replace --confirm-online` 驗證並更換。此操作不讀取稿件，不發起翻譯或重跑公開樣本，也不改動安裝驗證紀錄、自動更新授權或既有任務版本。

## 版本來源與重建

以本資料夾執行。MPI 來源須是含 PPT、輔材及 XMind 規則的 Git 工作目錄。建置器讀取其 HEAD 的已提交內容，忽略工作目錄的其他變更。另備含歷史提交的 mpi-strategy-c-codex Git 倉庫。所有輸出放在私有建置目錄，避免把下載連結或使用者資料加入 Git。

```sh
python -m pip install -r app/requirements.txt
python build.py /path/to/mpi-translations /path/to/mpi-strategy-c-codex /path/to/build/test/dist
python -B -m unittest discover -v
```

build-info.json 記錄三個來源提交、建置程式、檔案清單、安裝器及 ZIP 的 SHA-256。為重建同版，請保留此檔及 distribution 所在的 Git 提交，並使用相同的 Python 與壓縮環境。建置本身不會發行或上傳。

build.py 只讀取清單內檔案。基礎 T1 為 af795df6，T1-Codex 為 59c0c766。英文版建置時在暫存目錄套用 codex-model.patch，產生 mpi-codex-model-flex-2 並檢查新清單。保留上游版本與舊版收據。Codex 翻譯和譯後編輯不再比對 GPT 版本清單，仍須核對實際 GPT 型號、推理強度、提供者、角色和會話。執行時確認模型支援所選強度。DeepSeek 的模型和推理強度維持原設定。下載的 MPI 相容庫為 f3e7ad88，toolkit 為 2805cc74。文章依 T1-Codex，輔材依 SM-RG 1.1.0 和模板 MPI-SM-TPL 1.0.0，簡報依 PPT 1.0.1，心智圖依 XMind 1.0。專項檔以 checksums.json 為準。維護包附可獨立還原本版的 mpi-codex.zip 及獨立安裝器。升版時需再核對原始來源，不要直接壓縮整個工作目錄。

## 驗收

- 每次建置自動執行 `check_codex.py`，使用清單外的模擬 GPT 型號驗證譯後編輯流程，並確認錯誤的身分與審校設定仍會被拒絕。檢查失敗時停止打包。可用 `python -B distribution/check_codex.py R` 複查解壓後的套件。在兩平台分別使用未登入 GitHub 的本機帳戶驗證提示詞。不能用既有的成功標記判定新安裝成功。確認私有原稿不參與公開測試。測試錯誤金鑰、重試、取消及重新安裝，使用隔離帳戶避免覆蓋日常憑證。
- 安裝目錄記為 R，使用其中 .venv 的 Python 執行 `check_formats.py R 新的空白測試路徑`（路徑須尚不存在）。腳本只產生公開測試樣本並驗證路由、封裝、模板、原稿雜湊和輸出數量，內含預定英文字串。輔材預設交付英文版、對照版及非空的 UTF-8「審閱清單.txt」。清單的語義及完整性仍須逐項核實。這不能證明模型已翻譯或審校過整份檔案。
- 只在上述隔離樣本專案執行 `check_service.py R 測試路徑 --public-fixtures`。先檢查拒絕，再授予僅限該測試專案的授權，分別以四份固定短文測試 Pro 的回應，最後撤銷。會使用四次 API 額度。該工具不讀入使用者稿件作為送出文字。
- 獨立端到端測試請直接使用 Codex 及公開練習原稿，逐一選取，交替使用鍵盤與語音，檢查模型執行、獨立讀者與文件證據。檢查中英對照與英文稿一致；簡報逐頁檢查可編輯性、雙語區與媒體；導圖逐分支原生驗收。完成全流程仍需具名佛法審閱者核准該版譯稿才可定稿。
- 若 LibreOffice 缺少中文字形，先檢查安裝的中英字型及 Fontconfig 設定。本機以獨立程序指定可用的系統 fonts.conf 後重新渲染。檢查所有頁面，不能只看程式退出碼。

## 發行、停用與回復

1. 核對安裝器、壓縮包和清單，逐項檢查不含金鑰、私稿、私人位置、其他專案資料、使用者憑證或歷史成果。只把 mpi_setup.py 放在可撤銷且不列入公開搜尋的下載位置。持有連結的人可下載及轉發。
2. 在授權帳戶建立新的不公開列出的 Gist。透過該 Gist 的原始檔連結匿名下載，將下載檔存為建置目錄的 test/fetched.py，將實際 raw URL 存為 test/installer.url，重新比較位元組與 SHA-256。保留前一版供回復。避免在共享日誌中輸出連結。
3. 建好建置目錄的 delivery 和 media 子資料夾。執行 `python make_guide.py 建置目錄`。以 Chrome 列印 A4 快速指南，確認只有一頁，測試複製按鈕和純文字備份。教學錄製只使用不含下載連結的 demo.html。tutorial 內保存影片旁白、畫面及輸出程式，錄製與驗證用 Chrome、Playwright、macOS 中文語音和 FFmpeg。錄製需要相應的示範密碼框及公開樣本預覽。
4. 本次下載位置的管理網址僅存於維護者本機，見相鄰的「管理入口.txt」。停用時在 GitHub 移除本版 Gist，另查原網址是否仍被快取。已下載副本不會跟著消失。退回舊版可重新發送上一版已驗證的提示詞。舊的技能入口可在新版目錄的 previous-entry.md 找回（若存在）。
5. 要停用本機技能，先把對應 SKILL.md 移到技能目錄外的私人備份位置，重新開啟對話。保留譯稿、憑證和專案資料。更動系統憑證前須先核對共用狀況。

## 英語簽名自動更新

用 build.py 的 `--channel` 傳入固定的未列出英文更新 Gist ID。首次發行後沿用該 ID，逐版遞增 build.py 的 flow.json 序號。依上述步驟測試並回下載，使用 `python updates/sign.py en "$FLOW" "$URL" "$PACKAGE" > "$OUT/en.json"` 簽署，再替換該 Gist 內的 en.json。參見[簽章維護](updates/README.md)。下載連結不入庫。

start 在新稿開工前查簽名正式版。未同意日後公開樣本費用時回傳 pending-consent 並保留原版。使用者明確同意後可用 --confirm-public-smoke --allow-update-smoke 啟用。要撤回後續公開樣本授權，移走家目錄 .mpi-codex/allow-update-smoke。每版只自動嘗試一次付費驗證，失敗時保留原版，由使用者同意後再手動驗證。公開樣本授權不包含私稿。保留每篇 .mpi-flow-en.json 與對應版本。舊稿無標記時核對歷史版本。
