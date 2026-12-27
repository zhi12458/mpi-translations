import console as c

c.verified_installation()


def reset():
    c.screen.reset()


reset()
c.start(
    "codex", ["--no-alt-screen", "--sandbox", "workspace-write", "-a", "on-request"]
)
c.read(3)
c.typeit("@", 0.65)
c.child.send("\x1b[C")
c.read(0.75)
if "no matches" not in str(c.last) or "Filesystem Only" not in str(c.last):
    c.close()
    raise RuntimeError("確認已切換到檔案搜尋後再錄製")
c.typeit("正念", 0.55)
c.read(1.2)
c.show()
c.typeit("文", 0.75)
c.read(1.2)
if "正念文章.docx" not in "".join(c.last):
    raise ValueError("file missing")
c.child.send("\t")
c.read(1.1)
c.show()
c.typeit("幫我翻譯", 0.47)
c.read(1)
c.show()
c.save("file")
c.close()
