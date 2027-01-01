# 法語和日語流程更新

一次升級後，已安裝的 Codex 技能指示每篇新稿開工前查本語種正式版。獨立環境內的 cryptography 驗證 Ed25519 簽章，再核對安裝包 SHA-256。只接受較大的序號。失敗或另一篇正在更新時沿用現版並提示。不改系統排程或憑據。正式更新包可執行程式，應像首次安裝一樣信任維護者。普通 Git 提交不觸發流程升級。資料另按[資料更新](../資料更新.md)處理。

續做沿用原任務資料夾，包括隱藏的 .mpi-flow-fr.json 或 .mpi-flow-ja.json。不要清理使用中的版本目錄。升級前的舊稿先核對原紀錄。自訂入口不強制覆蓋。此功能適用於安裝器建立的技能入口，專案內直接讀取原始技能不經此入口。

## 維護者發布

1. 逐語種遞增 install_fr.py 或 distribution/ja/installer.py 的 FLOW。法語同步更新主 README 內單檔摘要。在乾淨提交跑兩平台安裝測試與回歸。使用 Python 3.12 和 cryptography>=44。
2. 法語用下方指令打包，發布至新的 fr- 開頭 GitHub Release。日語依[打包說明](../ja/README.md)沿用原有更新 Gist ID，發到新的未列出 Gist。日語連結與清單不提交公開倉庫。
3. 匿名回下載比對一致後，使用下方指令簽名。私鑰位於家目錄 .local/share/mpi-release/flow-ed25519，限本人讀取並應另作加密備份。不要提交、外傳或臨時換鑰。
4. 法語提交獨立的 distribution/updates/fr.json 至 main。日語更新原有專用 Gist 的 ja.json。匿名讀回並驗簽，確認兩語種入口新稿和續做正常。回退時把修復版以更高序號重發。

```sh
git archive -o "$OUT/mpi-fr-setup.zip" HEAD -- install_fr.py LICENSE codex-skills/mpi-translate-fr distribution/app/mpi_refs.py distribution/app/mpi_keys.py distribution/app/mpi_deepseek.py distribution/updates/mpi_update.py distribution/formats
python -B distribution/updates/sign.py "$LANGUAGE" "$FLOW" "$URL" "$PACKAGE" > "$OUT/$LANGUAGE.json"
```
