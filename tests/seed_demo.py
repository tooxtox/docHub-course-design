# -*- coding: utf-8 -*-
"""DocHub 演示数据填充脚本：在空数据目录上构建一套完整、可演示的协作数据。

用法（服务端以全新数据目录启动后执行）：
    python -X utf8 seed_demo.py            # 默认 http://127.0.0.1:8686
    DOCHUB_URL=http://127.0.0.1:8699 python -X utf8 seed_demo.py
结果摘要写入 docs/demo_seed.json（供截图 / 演示视频脚本读取仓库 ID、分享令牌等）。
"""
import base64
import json
import os
import sys

import requests

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS_DIR)
sys.path.insert(0, TESTS_DIR)
import fixtures

BASE = os.environ.get("DOCHUB_URL", "http://127.0.0.1:8686").rstrip("/")
OUT = os.environ.get("DOCHUB_SEED_OUT") or os.path.join(ROOT, "docs", "demo_seed.json")
PW = "DocHub@2026"


def call(method, path, token=None, params=None, json_body=None, data=None, files=None, raw=False):
    h = {}
    if token:
        h["Authorization"] = "Bearer " + token
    r = requests.request(method, BASE + path, params=params, json=json_body, data=data, files=files, headers=h, timeout=120)
    if raw:
        return r
    try:
        payload = r.json()
    except ValueError:
        payload = {}
    if r.status_code >= 400:
        raise RuntimeError("%s %s -> %d %s" % (method, path, r.status_code, str(payload)[:300]))
    return payload


def upload(rid, token, dirname, files, message):
    multipart = [("files", (os.path.basename(p), data, "application/octet-stream")) for p, data in files.items()]
    return call("POST", "/api/repos/%d/upload" % rid, token, data={"dir": dirname, "message": message}, files=multipart)


def make_pptx_v3():
    """在第二版演示文稿基础上追加“答辩安排”页，用于分支 feature/slides 的演示提交。"""
    import io
    from pptx import Presentation

    prs = Presentation(io.BytesIO(fixtures.make_pptx(2)))
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "答辩安排"
    tf = s.placeholders[1].text_frame
    tf.text = "答辩时间：2026 年 12 月 27 日"
    for b in ["演示流程：Web 端仓库浏览 → 差异对比 → 合并请求 → 桌面客户端同步", "准备材料：课程报告、演示视频、测试记录与代码压缩包"]:
        tf.add_paragraph().text = b
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def main():
    # ---------------- 1. 账号 ----------------
    users = {}
    first = True
    for uname, disp, email in (
        ("zhangwei", "张伟", "zhangwei@dochub.local"),
        ("lina", "李娜", "lina@dochub.local"),
        ("wangqiang", "王强", "wangqiang@dochub.local"),
        ("chenjing", "陈静", "chenjing@dochub.local"),
    ):
        r = call("POST", "/api/auth/register", json_body={"username": uname, "password": PW, "display_name": disp, "email": email})
        users[uname] = {"id": r["user"]["id"], "token": r["token"], "display_name": disp, "email": email}
        first = False
    T = {k: v["token"] for k, v in users.items()}
    # 李娜设为系统管理员
    call("PUT", "/api/admin/users/%d" % users["lina"]["id"], T["zhangwei"], json_body={"is_admin": True})
    print("[1/8] 账号就绪：zhangwei(管理员) lina(管理员) wangqiang(开发者) chenjing(只读)")

    # ---------------- 2. 组织 ----------------
    org = call("POST", "/api/orgs", T["zhangwei"], json_body={"name": "课程协作团队", "slug": "course-team", "description": "程序设计综合实践课程文档协作组，负责课程设计报告、演示文稿与数据表的协同维护。"})
    oid = org["org_id"]
    for uname, role in (("lina", "admin"), ("wangqiang", "developer"), ("chenjing", "readonly")):
        call("POST", "/api/orgs/%d/members" % oid, T["zhangwei"], json_body={"username": uname, "role": role})
    print("[2/8] 组织 course-team 与成员角色就绪")

    # ---------------- 3. 主仓库：course-design ----------------
    repo = call("POST", "/api/repos", T["zhangwei"], json_body={
        "name": "course-design", "description": "程序设计综合实践课程设计文档库（多格式文档版本管理演示仓库）",
        "owner_type": "org", "owner_id": oid, "visibility": "private", "init_readme": False})["repo"]
    rid = repo["id"]
    files1 = fixtures.all_files(1)
    files2 = fixtures.all_files(2)

    groups = {}
    for p, data in files1.items():
        dname, _ = os.path.split(p)
        groups.setdefault(dname, {})[p] = data
    msgs = {
        "": "初始化仓库：添加 README 与项目说明（第一版）",
        "说明文档": "上传设计报告、课程设计备注与小组成员通讯录（第一版）",
        "教学文档": "上传平台使用手册（第一版）",
        "数据统计": "上传实验成绩表（第一版）",
        "演示文稿": "上传开题汇报演示文稿（第一版）",
        "图片素材": "上传系统架构图与数据流示意图（第一版）",
    }
    head1 = None
    for dname in ["", "说明文档", "教学文档", "数据统计", "演示文稿", "图片素材"]:
        r = upload(rid, T["wangqiang"], dname, groups[dname], msgs[dname])
        head1 = r["commit"]["sha"]
    call("POST", "/api/repos/%d/tags" % rid, T["wangqiang"], json_body={"name": "v1.0", "commit": head1, "message": "第一版里程碑：文档结构定稿"})

    changed = [p for p in files2 if p in files1 and files2[p] != files1[p]]
    added = [p for p in files2 if p not in files1]
    changes = [{"op": "put", "path": p, "content_base64": base64.b64encode(files2[p]).decode()} for p in changed + added]
    r = call("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={"branch": "main", "message": "更新文档到第二版：补充冲突处理与协作规范", "changes": changes})
    head2 = r["commit"]["sha"]
    call("POST", "/api/repos/%d/tags" % rid, T["lina"], json_body={"name": "v2.0", "commit": head2, "message": "第二版：补充冲突处理与协作规范"})
    print("[3/8] 主仓库 course-design：#%d，%d 个文件，v1.0 / v2.0 两个里程碑标签" % (rid, len(files1)))

    # ---------------- 4. 分支、合并请求、评论 ----------------
    # 4.1 分支 feature/notes（并行修改 → 审核 → 三方合并）
    call("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/notes", "from": head2})
    call("POST", "/api/repos/%d/commit" % rid, T["lina"], json_body={
        "branch": "feature/notes", "message": "补充评审记录并完善设计备注",
        "changes": [
            {"op": "put", "path": "说明文档/课程设计备注.txt", "content_text": files2["说明文档/课程设计备注.txt"].decode() + "\n六、合并请求评审：至少一名管理员审核通过后方可合并。\n"},
            {"op": "put", "path": "说明文档/评审记录.txt", "content_text": "评审记录\n\n第一次评审：2026-12-18，通过。\n"},
        ]})
    r = call("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={
        "message": "主分支并行更新项目说明",
        "changes": [{"op": "put", "path": "说明文档/项目说明.md", "content_text": files2["说明文档/项目说明.md"].decode() + "\n## 主分支新增\n\n- 王强在 main 上并行补充的说明。\n"}]})
    main_sha2 = r["commit"]["sha"]
    pr1 = call("POST", "/api/repos/%d/pulls" % rid, T["lina"], json_body={
        "title": "补充评审记录与设计备注", "description": "在 feature/notes 分支补充评审记录，并完善设计备注中的合并请求说明。",
        "source_branch": "feature/notes", "target_branch": "main"})["pull_id"]
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr1), T["wangqiang"], json_body={"kind": "comment", "body": "建议在评审记录中补充日期。"})
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr1), T["zhangwei"], json_body={"kind": "comment", "body": "请把评审日期补上。"})
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr1), T["zhangwei"], json_body={"kind": "approve", "body": "内容完整，同意合并。"})
    mr = call("POST", "/api/repos/%d/pulls/%d/merge" % (rid, pr1), T["lina"], json_body={})
    merge_sha = mr["merge_sha"]

    # 4.2 分支 feature/slides（可合并的待审核请求，已通过审核等待合并）
    call("POST", "/api/repos/%d/branches" % rid, T["lina"], json_body={"name": "feature/slides", "from": merge_sha})
    call("POST", "/api/repos/%d/commit" % rid, T["lina"], json_body={
        "branch": "feature/slides", "message": "开题汇报演示文稿新增“答辩安排”页",
        "changes": [{"op": "put", "path": "演示文稿/开题汇报.pptx", "content_base64": base64.b64encode(make_pptx_v3()).decode()}]})
    pr2 = call("POST", "/api/repos/%d/pulls" % rid, T["lina"], json_body={
        "title": "开题汇报演示文稿新增“答辩安排”页", "description": "在演示文稿末尾追加答辩安排页，说明答辩时间、演示流程与准备材料，请审核。",
        "source_branch": "feature/slides", "target_branch": "main"})["pull_id"]
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr2), T["wangqiang"], json_body={"kind": "comment", "body": "新增的“答辩安排”页很清晰，建议管理员审核后合并。"})
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr2), T["zhangwei"], json_body={"kind": "approve", "body": "页面内容安排合理，同意合并。"})

    # 4.3 分支 feature/conflict（与主分支修改同一文件 → 合并冲突演示）
    call("POST", "/api/repos/%d/branches" % rid, T["wangqiang"], json_body={"name": "feature/conflict", "from": merge_sha})
    call("POST", "/api/repos/%d/commit" % rid, T["wangqiang"], json_body={
        "branch": "feature/conflict", "message": "分支修改 README 的协作规范章节",
        "changes": [{"op": "put", "path": "README.md", "content_text": files2["README.md"].decode() + "\n## 分支补充：文档评审流程\n\n- 文档修改后在分支发起合并请求，由管理员审核后合并。\n"}]})
    r = call("POST", "/api/repos/%d/commit" % rid, T["zhangwei"], json_body={
        "message": "主分支完善 README 的快速开始章节",
        "changes": [{"op": "put", "path": "README.md", "content_text": files2["README.md"].decode() + "\n## 快速开始\n\n1. 注册并登录 DocHub；\n2. 创建或加入组织，新建文档仓库；\n3. 上传文档、在线编辑并在分支上发起合并请求。\n"}]})
    pr3 = call("POST", "/api/repos/%d/pulls" % rid, T["wangqiang"], json_body={
        "title": "README 增加文档评审流程说明", "description": "在 README 中补充文档评审流程，和主分支的“快速开始”章节位于同一文件。",
        "source_branch": "feature/conflict", "target_branch": "main"})["pull_id"]
    call("POST", "/api/repos/%d/pulls/%d/events" % (rid, pr3), T["zhangwei"], json_body={"kind": "approve", "body": "内容同意，合并时请注意 README.md 的冲突。"})

    # 4.4 已关闭的请求
    call("POST", "/api/repos/%d/branches" % rid, T["wangqiang"], json_body={"name": "feature/draft-materials", "from": merge_sha})
    pr4 = call("POST", "/api/repos/%d/pulls" % rid, T["wangqiang"], json_body={
        "title": "（草稿）整理原始素材目录", "description": "先占位，素材整理完成后再补充内容。",
        "source_branch": "feature/draft-materials", "target_branch": "main"})["pull_id"]
    call("POST", "/api/repos/%d/pulls/%d/close" % (rid, pr4), T["wangqiang"])

    # 4.5 文件评论与提交评论
    call("POST", "/api/repos/%d/comments" % rid, T["wangqiang"], json_body={"target_type": "file", "target_id": "说明文档/课程设计备注.txt", "body": "备注已经比较完整，建议再补充评审流程。"})
    call("POST", "/api/repos/%d/comments" % rid, T["lina"], json_body={"target_type": "file", "target_id": "说明文档/课程设计备注.txt", "body": "已在 feature/notes 分支补充评审记录，欢迎复核。"})
    call("POST", "/api/repos/%d/comments" % rid, T["zhangwei"], json_body={"target_type": "commit", "target_id": merge_sha, "body": "三方合并结果验证通过：两边的修改都已保留。"})
    print("[4/8] 分支 5 个、合并请求 4 个（已合并 / 待审核 / 冲突演示 / 已关闭）、评论与通知已生成")

    # ---------------- 5. 分享链接 ----------------
    sh_repo = call("POST", "/api/repos/%d/shares" % rid, T["lina"], json_body={"permission": "read", "expires_days": 7})
    sh_file = call("POST", "/api/repos/%d/shares" % rid, T["zhangwei"], json_body={"path": "数据统计/实验成绩表.xlsx", "permission": "download", "expires_days": 1})
    print("[5/8] 分享链接：仓库只读 %s ；单文件可下载 %s" % (sh_repo["token"][:8] + "…", sh_file["token"][:8] + "…"))

    # ---------------- 6. 其他仓库 ----------------
    # 6.1 公开仓库 zhangwei/course-notes
    r2 = call("POST", "/api/repos", T["zhangwei"], json_body={
        "name": "course-notes", "description": "《程序设计综合实践》课程笔记与参考资料（公开）", "visibility": "public", "init_readme": True})["repo"]
    rid2 = r2["id"]
    call("POST", "/api/repos/%d/commit" % rid2, T["zhangwei"], json_body={
        "message": "添加版本控制基础笔记与需求分析模板",
        "changes": [
            {"op": "put", "path": "课程笔记/01-版本控制基础.md", "content_text": "# 版本控制基础\n\n- 版本库（Repository）：保存全部文件与历史版本。\n- 提交（Commit）：一次可追溯的修改快照。\n- 分支（Branch）：并行开发互不干扰。\n- 合并请求（Pull Request）：审核后再合并，保证质量。\n"},
            {"op": "put", "path": "课程笔记/02-需求分析方法.md", "content_text": "# 需求分析方法\n\n1. 功能需求：系统必须提供的服务。\n2. 非功能需求：性能、安全、可用性等约束。\n3. 需求规格说明书：用例图 + 需求列表 + 验收标准。\n"},
            {"op": "put", "path": "课程笔记/03-期末复习提纲.txt", "content_text": "期末复习提纲\n\n一、版本管理：对象存储、提交 DAG、分支与合并\n二、文档解析：Word / Excel / PPT / PDF\n三、协作流程：合并请求、审核、评论与通知\n四、系统运维：备份、恢复、垃圾回收\n"},
        ]})
    # 6.2 私有仓库 course-team/graduation-thesis
    r3 = call("POST", "/api/repos", T["lina"], json_body={
        "name": "graduation-thesis", "description": "毕业设计（论文）正文与答辩材料（组织私有）", "owner_type": "org", "owner_id": oid,
        "visibility": "private", "init_readme": False})["repo"]
    rid3 = r3["id"]
    upload(rid3, T["lina"], "论文正文", {"论文正文/毕业设计说明书.docx": fixtures.make_docx(1)}, "上传毕业设计说明书初稿")
    upload(rid3, T["wangqiang"], "答辩材料", {"答辩材料/中期检查汇报.pptx": fixtures.make_pptx(1)}, "上传中期检查汇报演示文稿")
    call("POST", "/api/repos/%d/commit" % rid3, T["lina"], json_body={
        "message": "修订毕业设计说明书：更新摘要与系统设计章节",
        "changes": [{"op": "put", "path": "论文正文/毕业设计说明书.docx", "content_base64": base64.b64encode(fixtures.make_docx(2)).decode()}]})
    # 6.3 归档仓库
    call("PATCH", "/api/repos/%d" % rid3, T["lina"], json_body={"archived": True})
    # 6.4 回收站仓库
    r4 = call("POST", "/api/repos", T["zhangwei"], json_body={"name": "old-materials", "description": "往期课程资料（已归档到回收站）", "visibility": "private", "init_readme": True})["repo"]
    call("DELETE", "/api/repos/%d" % r4["id"], T["zhangwei"])
    print("[6/8] 其他仓库：course-notes(公开) #%d，graduation-thesis(归档) #%d，old-materials(回收站)" % (rid2, rid3))

    # ---------------- 7. 后台：初始备份 ----------------
    bk = call("POST", "/api/admin/backup", T["zhangwei"], json_body={"note": "演示环境初始数据备份"})
    print("[7/8] 初始备份：%s（%d 字节）" % (bk["backup"]["name"], bk["backup"]["size"]))

    # ---------------- 8. 输出摘要 ----------------
    seed = {
        "base": BASE, "password": PW,
        "users": {k: {"username": k, "display_name": v["display_name"], "id": v["id"]} for k, v in users.items()},
        "org_id": oid,
        "repo_course_design": {"id": rid, "head_v1": head1, "head_v2": head2, "merge_sha": merge_sha,
                               "prs": {"merged": pr1, "open_mergeable": pr2, "open_conflict": pr3, "closed": pr4}},
        "repo_course_notes": {"id": rid2},
        "repo_thesis": {"id": rid3},
        "repo_trash": {"id": r4["id"]},
        "shares": {"repo_read": sh_repo["token"], "file_download": sh_file["token"]},
        "backup": bk["backup"]["name"],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(seed, f, ensure_ascii=False, indent=2)
    print("[8/8] 演示数据填充完成，摘要写入 %s" % OUT)


if __name__ == "__main__":
    main()
