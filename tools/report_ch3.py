# -*- coding: utf-8 -*-
"""课程报告正文：三、实现说明（关键代码及注释）。"""

BLOCKS = [
    ("h1", "三、实现说明（关键代码及注释）"),
    ("p", "本章按照“存储与版本模型 → 文档解析与差异 → 同步协议 → 权限与协作 → 前端与客户端 → 运维”的顺序说明系统关键实现，并给出核心代码片段与注释。为便于阅读，部分代码片段对错误分支和日志语句做了删节，保留了算法主干，完整代码见交付的源码文件。"),
    ("h2", "3.1 工程结构与模块划分"),
    ("p", "工程按“服务端 / Web 前端 / 桌面客户端 / 测试与工具 / 文档”组织，服务端又按职责拆分为 8 个 Python 模块，模块之间通过普通函数调用协作，没有引入额外的框架抽象。工程目录与各文件职责如表 3-1 所示。"),
    ("table", "表 3-1 工程目录与模块职责", ["路径", "职责说明"], [
        ["server/app.py", "Flask 应用与全部路由：认证、组织、仓库、文件与预览、提交与对比、分支标签、锁、评论、合并请求、通知、分享、同步协议、管理后台"],
        ["server/db.py", "数据库连接工厂、20 张表的建表脚本、系统设置读写、UTC 时间工具"],
        ["server/storage.py", "对象库读写与去重、清单规范化与读写、提交标识计算、路径规范化、审计与通知工具函数"],
        ["server/auth.py", "口令哈希与校验、令牌签发与验证、组织/仓库权限矩阵（repo_access）"],
        ["server/parsers.py", "按扩展名识别格式，将各类文档解析为统一结构的预览数据与差异输入"],
        ["server/diffing.py", "跨格式差异引擎：文本、CSV、Word、Excel、PowerPoint 与二进制基本信息"],
        ["server/repo_logic.py", "提交图遍历、祖先判定、最近公共祖先、三方合并、清单差异、提交创建"],
        ["server/backup.py", "zip 备份与恢复、回收站过期清理、定时备份后台线程"],
        ["web/", "index.html + css/style.css + js/(core/preview/pages/repo/pages2/boot).js 原生单页应用"],
        ["desktop/", "core.py 同步核心库、dochub_client.py Tkinter 界面、build.bat 打包脚本、dist/DocHubClient.exe"],
        ["tests/", "测试数据生成器、端到端测试、演示数据、Web 走查、桌面 GUI 走查、截图与录屏脚本"],
        ["tools/", "报告图表与演示视频合成脚本"],
    ], [4.3, 11.3]),
    ("h2", "3.2 内容寻址存储与提交标识"),
    ("p", "文件内容以 SHA-256 为键存入对象库，目录按哈希前两位分桶。写入时先写临时文件再原子改名，若相同内容已存在则直接复用，因此同一份模板、同一张图片在多次提交中只会占用一份磁盘空间。清单（manifest）是路径到“哈希 + 大小”的映射，序列化时对路径排序且不带多余空白，保证同一文件集合得到同一份清单对象。"),
    ("code", "代码 3-1 内容寻址对象的写入与去重（server/storage.py）",
     '''def save_object(conn, data, commit=True):
    """按内容哈希写入对象；相同内容自动去重。返回 (hash, size)。"""
    h = hashlib.sha256(data).hexdigest()
    size = len(data)
    p = obj_path(h)                      # objects/<前2位>/<完整哈希>
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp-" + str(os.getpid())
        with open(tmp, "wb") as f:       # 先写临时文件，再原子替换
            f.write(data)
        os.replace(tmp, p)
    cur = conn.execute(
        "INSERT OR IGNORE INTO objects(hash,size,created_at) VALUES(?,?,?)",
        (h, size, db.now_iso()))
    if cur.rowcount and commit:
        conn.commit()
    return h, size

def canonical_manifest(files):
    """规范化的清单 JSON。files: {path: {'hash':..,'size':..}}"""
    clean = {p: {"hash": v["hash"], "size": int(v["size"])}
             for p, v in sorted(files.items())}
    return json.dumps({"files": clean, "version": 1},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))'''),
    ("p", "提交标识由父提交、第二父、清单哈希、作者、创建时间和提交说明共同计算，客户端与服务端使用同一算法（代码 3-2）。服务端在接收推送时会重新计算并比对，因此任何字段被篡改或传输损坏的提交都无法入库。"),
    ("code", "代码 3-2 提交标识的计算（server/storage.py）",
     '''def compute_commit_sha(parent, parent2, manifest_hash, author, created_at, message):
    """提交标识：对提交元数据做 SHA-1，服务端与桌面客户端使用同一算法。"""
    payload = "\\n".join([parent or "", parent2 or "", manifest_hash,
                         author, created_at, message or ""])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()'''),
    ("h2", "3.3 提交图、快进校验与三方合并"),
    ("p", "提交记录保存两个父指针，普通提交只有 parent_sha，合并提交同时有 parent2_sha，由此构成有向无环图（DAG）。判断某次推送是否为快进，等价于判断“远程旧分支头是否为新分支头的祖先”；寻找两个提交的最近公共祖先（merge base）时，先求出目标头部的全部祖先集合，再从源头部按层序 BFS，第一个落入祖先集合的节点即为最近公共祖先。"),
    ("p", "三方合并以 merge base、目标分支（ours）和源分支（theirs）三份清单为输入：若两侧哈希相同则保留；若只有一侧相对 base 发生变化则采用变化侧；若两侧相对 base 都发生了变化且结果不同，则记为冲突。合并请求接口在发现任何冲突时返回 409 并列出冲突文件，不会修改目标分支；桌面客户端则把冲突清单交给用户逐文件决策后再生成合并提交。"),
    ("code", "代码 3-3 祖先判定、最近公共祖先与三方合并清单（server/repo_logic.py）",
     '''def ancestry(conn, repo_id, sha):
    """返回从 sha 出发（含自身）所有可达祖先提交的字典 {sha: row}。"""
    out, stack = {}, [sha] if sha else []
    while stack:
        s = stack.pop()
        if not s or s in out:
            continue
        c = get_commit(conn, repo_id, s)
        if not c:
            continue
        out[s] = c
        if c["parent_sha"]:
            stack.append(c["parent_sha"])
        if c["parent2_sha"]:             # 合并提交沿第二父继续回溯
            stack.append(c["parent2_sha"])
    return out

def is_ancestor(conn, repo_id, anc, sha):
    """anc 是否为 sha 的祖先（空 anc 视为根之前，恒为真）。"""
    if not anc:
        return True
    if not sha:
        return False
    if anc == sha:
        return True
    return anc in ancestry(conn, repo_id, sha)

def three_way_merge(base, ours, theirs):
    """三路合并清单：只有一侧改动则采用改动侧；两侧改动不同则记为冲突（暂取 ours）。"""
    merged, conflicts = {}, []
    for p in sorted(set(base) | set(ours) | set(theirs)):
        b = (base.get(p) or {}).get("hash")
        o = (ours.get(p) or {}).get("hash")
        t = (theirs.get(p) or {}).get("hash")
        if o == t:                          # 两侧一致（含同时删除）
            if o:
                merged[p] = ours[p]
        elif o == b:                        # 只有源分支修改
            if t:
                merged[p] = theirs[p]
        elif t == b:                        # 只有目标分支修改
            if o:
                merged[p] = ours[p]
        else:                               # 两侧都修改且不同 → 冲突
            conflicts.append({"path": p, "base": b, "ours": o, "theirs": t})
            merged[p] = ours[p] if o else theirs[p]
    return merged, conflicts'''),
    ("p", "版本回滚同样基于该模型实现：整分支回滚时取出目标版本的清单，与当前分支头之间生成一个普通新提交，不删除任何历史；单文件回滚则只替换清单中的一个路径后生成新提交。所有分支与标签都只是指向提交的引用，因此创建分支、打标签、回滚都不会产生额外的存储副本。"),
    ("h2", "3.4 多格式解析与在线预览"),
    ("p", "解析模块通过扩展名映射表识别 12 类格式，并为每类格式返回统一的预览结构（包含格式标签、摘要信息和格式相关的 preview 字段），前端根据格式名选择对应的渲染器。对于旧版 .doc/.xls/.ppt，模块采用可见字符串抽取的降级策略：在二进制中提取连续可打印 ASCII 串和 UTF-16LE 字符串，去重后限量返回，并提示“旧版二进制格式无法完整解析”，从而在保持系统可用的同时如实告知能力边界。"),
    ("code", "代码 3-4 格式识别与差异策略选择（server/parsers.py）",
     '''FORMAT_BY_EXT = {
    ".docx": "docx", ".doc": "doc", ".xlsx": "xlsx", ".xls": "xls",
    ".pptx": "pptx", ".ppt": "ppt", ".txt": "txt", ".md": "markdown",
    ".markdown": "markdown", ".csv": "csv", ".tsv": "csv", ".pdf": "pdf",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image",
    ".bmp": "image", ".webp": "image", ".svg": "image",
}

def detect_format(path):
    """根据扩展名识别文档格式；未知返回 binary。"""
    ext = os.path.splitext(path or "")[1].lower()
    return FORMAT_BY_EXT.get(ext, "binary")

def diff_kind(fmt):
    """该格式采用哪种差异比对策略。"""
    if fmt in TEXT_FORMATS:      # txt / markdown
        return "text"
    if fmt == "csv":
        return "csv"
    if fmt == "docx":
        return "docx"
    if fmt == "xlsx":
        return "xlsx"
    if fmt == "pptx":
        return "pptx"
    return "binary"              # pdf / 图片 / 旧版 doc/xls/ppt / 其它'''),
    ("p", "各格式的具体解析方式如下：Word 使用 python-docx 按文档顺序遍历段落与表格，记录段落样式级别（标题 / 正文）和表格二维数据；Excel 使用 openpyxl 读取工作表名、行列数与最多 200 行 × 40 列的数据；PowerPoint 使用 python-pptx 逐页抽取标题占位符、正文要点、表格以及备注；PDF 读取页数并以 PyMuPDF 抽取前几页文本，同时把原始字节以内嵌方式返回给浏览器内置阅读器；CSV 解析为行列表；Markdown 与纯文本按编码探测（UTF-8、GB18030、UTF-16 等）解码后分行返回；图片读取像素尺寸，SVG 则解析 viewBox。"),
    ("h2", "3.5 跨格式差异引擎"),
    ("p", "差异引擎对每一对文件先按格式选择策略，再把结果统一包装为 {engine, 变化统计 stats, 具体数据}，前端只需按 engine 渲染。文本与 CSV 的公共基础是把两个行序列对齐：使用 difflib.SequenceMatcher 求出 equal / delete / insert / replace 操作码，再展开成逐行并排记录，其中 replace 区间内能一一对应的行标记为“修改”，多出来的行分别标记为新增或删除。对于被修改的文本行，再用字符级 SequenceMatcher 生成段内高亮片段。"),
    ("code", "代码 3-5 行序列对齐与新增/删除/修改标注（server/diffing.py）",
     '''def build_rows(a_lines, b_lines):
    """把两个行序列对齐成并排行：[{t:'eq'|'add'|'del'|'mod', an, bn, a, b}]。"""
    a_lines, ta = _clip_lines(a_lines)        # 超过 1200 行时截断并记录截断标记
    b_lines, tb = _clip_lines(b_lines)
    sm = difflib.SequenceMatcher(None, a_lines, b_lines, autojunk=False)
    rows, stats = [], {"added": 0, "removed": 0, "modified": 0, "unchanged": 0}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                rows.append({"t": "eq", "an": i1 + k + 1, "bn": j1 + k + 1,
                             "a": a_lines[i1 + k], "b": b_lines[j1 + k]})
                stats["unchanged"] += 1
        elif tag == "delete":
            for k in range(i1, i2):
                rows.append({"t": "del", "an": k + 1, "bn": None, "a": a_lines[k], "b": None})
                stats["removed"] += 1
        elif tag == "insert":
            for k in range(j1, j2):
                rows.append({"t": "add", "an": None, "bn": k + 1, "a": None, "b": b_lines[k]})
                stats["added"] += 1
        else:  # replace：能一一对应的标为 mod，多出来的标 add / del
            for k in range(max(i2 - i1, j2 - j1)):
                ai = i1 + k if i1 + k < i2 else None
                bj = j1 + k if j1 + k < j2 else None
                if ai is not None and bj is not None:
                    rows.append({"t": "mod", "an": ai + 1, "bn": bj + 1,
                                 "a": a_lines[ai], "b": b_lines[bj]})
                    stats["modified"] += 1
                elif ai is not None:
                    rows.append({"t": "del", "an": ai + 1, "bn": None, "a": a_lines[ai], "b": None})
                    stats["removed"] += 1
                else:
                    rows.append({"t": "add", "an": None, "bn": bj + 1, "a": None, "b": b_lines[bj]})
                    stats["added"] += 1
    return rows, stats, (ta or tb)'''),
    ("p", "在行级对齐之上，各富文本格式又有专门处理：CSV 在行对齐后逐列比较，标出变化列下标并保留两侧单元格数组；Word 将段落块（标题与正文）按行对齐后生成段落级差异，对被修改段落做字符级高亮，对表格则按“行号、列号”逐单元格对比并给出旧值与新值；Excel 先比较工作表名集合识别新增、删除和保留的工作表，再对每张工作表按行对齐并逐单元格比较，输出形如“D3：86 → 91”的变化列表；PowerPoint 先按页比对标题与文本行签名，识别新增页、删除页与修改页，再在修改页内给出逐行差异。PDF、图片、旧版文档与其他二进制文件返回基本信息对比，包括两侧哈希前缀、大小差与是否相同。"),
    ("h2", "3.6 同步协议与断点续传"),
    ("p", "同步协议由对象传输与引用更新两阶段组成，Web 端与桌面端共用同一套服务端接口。第一阶段是对象传输：客户端先调用 objects/check 批量询问服务端缺失哪些对象，再对每个缺失对象调用 objects/upload，以 256 KB 为块、携带 hash、offset、size 参数上传；服务端在 tmp 目录写入 <hash>.part 临时文件，若客户端上传偏移与文件当前长度不一致，则返回 resync 与已接收偏移，让客户端从断点继续；当累计长度等于对象大小时，服务端流式计算整个文件的 SHA-256，与声明哈希比对一致后才原子登记为正式对象。下载方向提供 Range 支持，客户端在本地保留 .part 文件，失败后按已下载偏移继续请求并最终校验哈希。"),
    ("code", "代码 3-6 服务端对象分块上传与断点续传（server/app.py，有删节）",
     '''@app.route("/api/repos/<int:rid>/objects/upload", methods=["POST"])
@login_required
def object_upload(rid):
    repo, acc = load_repo(rid, "write")          # 需要仓库写权限
    h = request.args.get("hash", "")
    require(storage.HASH_RE.match(h) is not None, "哈希格式不合法")
    size = int(request.args.get("size", "0"))
    offset = int(request.args.get("offset", "0"))
    require(0 < size <= 2 * 1024 * 1024 * 1024, "对象大小不合法（最大 2GB）")
    chunk = request.get_data(cache=False)
    existing = g.db.execute("SELECT size FROM objects WHERE hash=?", (h,)).fetchone()
    if existing and os.path.exists(storage.obj_path(h)):
        return ok(exists=True, complete=True, received=existing["size"], size=existing["size"])
    with upload_lock(h):                          # 同一对象的上传串行化
        g.db.execute("BEGIN IMMEDIATE")
        try:
            tmp = os.path.join(db.TMP_DIR, h + ".part")
            cur = os.path.getsize(tmp) if os.path.exists(tmp) else 0
            if offset != cur:                      # 客户端偏移过期 → 返回已接收长度
                g.db.rollback()
                return ok(exists=False, complete=False, received=cur, size=size, resync=True)
            if cur + len(chunk) > size:
                g.db.rollback()
                raise ApiError(400, "接收数据超过对象声明大小")
            if chunk:
                with open(tmp, "ab") as f:
                    f.write(chunk)
            new = cur + len(chunk)
            if new == size:                        # 收齐后整体校验 SHA-256
                hasher = hashlib.sha256()
                with open(tmp, "rb") as f:
                    for block in iter(lambda: f.read(1024 * 1024), b""):
                        hasher.update(block)
                if hasher.hexdigest() != h:
                    safe_unlink(tmp)
                    raise ApiError(422, "内容哈希校验失败，对象可能已损坏", received=0)
                storage.register_object_file(g.db, h, size, tmp)   # 原子登记为正式对象
                g.db.commit()
                return ok(exists=False, complete=True, received=new, size=size)
            g.db.commit()
            return ok(exists=False, complete=False, received=new, size=size)
        except ApiError:
            raise
        except Exception:
            g.db.rollback()
            raise'''),
    ("p", "第二阶段是引用更新。客户端按“父先子后”的拓扑顺序收集远程不可达的提交（包括双父合并提交），把所有清单与文件对象补齐后调用 push。服务端在单个写事务中逐条校验每个提交的 SHA 格式、作者一致性、提交标识重算、父提交是否存在、清单及全部文件对象是否存在且大小一致，全部通过后写入提交表；最后执行快进校验 is_ancestor(旧头, 新头)，不满足则整体回滚并返回 409 与远程最新头部。"),
    ("code", "代码 3-7 推送的提交校验与快进判定（server/app.py，有删节）",
     '''@app.route("/api/repos/<int:rid>/push", methods=["POST"])
@login_required
def sync_push(rid):
    repo, acc = load_repo(rid, "write")
    d = body()
    branch_name = normalize_branch_name(d.get("branch") or repo["default_branch"])
    commits = d.get("commits") or []
    branch = repo_logic.get_branch(g.db, rid, branch_name)
    old_head = branch["head_sha"] if branch else None
    head, pushed = old_head, 0
    try:
        g.db.execute("BEGIN IMMEDIATE")
        for c in commits:
            sha, parent = c.get("sha") or "", c.get("parent_sha") or None
            parent2, manifest_hash = c.get("parent2_sha") or None, c.get("manifest_hash") or ""
            message, author_name = c.get("message") or "", c.get("author_name") or ""
            created_at = c.get("created_at") or ""
            require(re.match(r"^[0-9a-f]{40}$", sha) is not None, "提交标识格式不合法")
            require(author_name == g.user["username"], "提交作者必须与当前登录用户一致")
            expected = storage.compute_commit_sha(parent, parent2, manifest_hash,
                                                  author_name, created_at, message)
            require(expected == sha, "提交 %s 的校验和不匹配" % sha[:8])
            require(not repo_logic.get_commit(g.db, rid, sha), "提交已存在于仓库")
            if parent is not None:     # 提交必须按从旧到新的顺序推送
                require(repo_logic.get_commit(g.db, rid, parent) is not None, "父提交不存在")
            if parent2 is not None:
                require(repo_logic.get_commit(g.db, rid, parent2) is not None, "第二父提交不存在")
            manifest = storage.load_manifest(g.db, manifest_hash)
            require(manifest is not None, "清单对象缺失")
            for p, v in manifest.items():      # 清单引用的对象必须齐全且大小一致
                require(storage.has_object(g.db, v["hash"]) and os.path.exists(storage.obj_path(v["hash"])),
                        "文件对象缺失：%s（%s）" % (v["hash"][:8], p))
                require(storage.get_object_size(g.db, v["hash"]) == v.get("size"), "对象大小与清单不一致")
            g.db.execute(
                "INSERT INTO commits(repo_id,sha,parent_sha,parent2_sha,manifest_hash,"
                "author_id,author_name,message,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (rid, sha, parent, parent2, manifest_hash, g.user["id"], author_name, message, created_at))
            head, pushed = sha, pushed + 1
        # 快进校验：推送后的新头必须包含原分支头作为祖先（普通提交与合并提交均适用）
        if old_head is not None and not repo_logic.is_ancestor(g.db, rid, old_head, head):
            raise ApiError(409, "非快进推送：远程分支 %s 上有本地尚未同步的提交，请先拉取合并后再推送" % branch_name,
                           reason="non-fast-forward", remote_head=old_head)
        repo_logic.set_branch_head(g.db, rid, branch_name, head)
        storage.audit(g.db, g.user, "push", repo_id=rid, detail="推送 %d 个提交到 %s" % (pushed, branch_name))
        g.db.commit()
        return ok(head=head, commits=pushed)
    except ApiError:
        g.db.rollback()
        raise'''),
    ("p", "客户端一侧的对应实现如下：先向服务端查询对象接收偏移（status 接口），若对象已存在则跳过；之后循环切片上传，每块上传成功后用服务端返回的 received 推进偏移；遇到网络异常则递增重试计数，重新查询已接收偏移后从断点继续。测试脚本通过 on_fail_once 钩子在上传中途人为抛出连接异常，验证了 1.5 MB 左右的大文件能在模拟中断后从断点续传成功。"),
    ("code", "代码 3-8 客户端对象分块上传与失败重试续传（desktop/core.py，有删节）",
     '''def _upload_object(repo, h, data, token, progress=None, on_fail_once=False):
    """分块上传对象；支持从服务器已接收的偏移处续传，失败自动重试。"""
    rid, server, size = repo.repo_id, repo.server, len(data)
    status = api_call(server, "GET", "/api/repos/%d/objects/status/%s" % (rid, h), token=token)
    if status.get("exists"):
        return
    offset = int(status.get("received") or 0)
    attempts, injected = 0, False
    while offset < size:
        chunk = data[offset:offset + CHUNK_SIZE]        # CHUNK_SIZE = 256KB
        try:
            params = {"hash": h, "offset": offset, "size": size}
            r = api_call(server, "POST", "/api/repos/%d/objects/upload" % rid, token=token,
                         params=params, data=chunk,
                         headers={"Content-Type": "application/octet-stream"}, timeout=60)
            if r.get("complete"):
                return
            offset = int(r.get("received") or (offset + len(chunk)))   # 服务端已接收偏移
            if on_fail_once and not injected and 0 < offset < size:
                injected = True
                raise requests.ConnectionError("simulated network drop")
        except requests.RequestException as e:
            attempts += 1
            if attempts > MAX_RETRIES:
                raise NetworkError("上传对象 %s 失败：%s" % (h[:8], str(e)[:80]))
            time.sleep(0.3 * attempts)
            st = api_call(server, "GET", "/api/repos/%d/objects/status/%s" % (rid, h), token=token)
            offset = int(st.get("received") or 0)       # 重新查询断点后继续
    return'''),
    ("p", "拉取方向的处理逻辑是：先取远程分支头，若本地是其祖先则直接快进；若远程是本地祖先则提示本地领先；否则分叉，取 merge base 做三方合并。分叉时客户端会把冲突细分为 both-modified（双方修改）、both-added（双方新增同名文件）、modify-delete（本地修改远程删除）、delete-modify（本地删除远程修改）以及 dirty-vs-remote（未提交的本地修改与远程改动重叠）。只要存在任一冲突，就不改动 HEAD 与工作区，而是把冲突清单返回给界面；用户逐文件选择处理方式后，由 resolve_conflicts 重建合并清单、落地工作区文件并生成双父合并提交。"),
    ("h2", "3.7 认证、令牌与权限控制"),
    ("p", "口令采用 PBKDF2-HMAC-SHA256，每个用户独立 16 字节盐，迭代 120000 次；校验时使用 hmac.compare_digest 做恒定时间比较，避免时序侧信道。令牌在登录或手动创建时生成（dh_ 前缀 + 48 位十六进制随机数），通过 Authorization: Bearer 头传递。权限计算集中在 repo_access 函数中：依次考虑系统管理员、仓库个人所有者、仓库可见性（public/internal 允许任意登录用户查看）、组织角色以及仓库成员角色，最终归并为 view、write、admin 三个能力位，所有接口只需按需调用 load_repo(rid, “view” / “write” / “admin”)。"),
    ("code", "代码 3-9 口令哈希、校验与仓库权限计算（server/auth.py，有删节）",
     '''def hash_password(password, salt):
    """PBKDF2-HMAC-SHA256 口令哈希（12 万次迭代）。"""
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             bytes.fromhex(salt), 120000)
    return dk.hex()

def authenticate(conn, username, password):
    u = get_user_by_name(conn, (username or "").strip())
    if not u:
        return None
    if hmac.compare_digest(hash_password(password or "", u["salt"]), u["password_hash"]):
        return u
    return None

def repo_access(conn, repo, user):
    """计算用户对仓库的访问能力：view / write / admin 与角色名。"""
    res = {"view": False, "write": False, "admin": False, "role": None}
    if user is None:                          # 游客仅可看公开仓库
        res["view"] = repo["visibility"] == "public"
        return res
    uid = user["id"]
    if user["is_admin"]:
        return {"view": True, "write": True, "admin": True, "role": "admin"}
    if repo["owner_type"] == "user" and repo["owner_id"] == uid:
        return {"view": True, "write": True, "admin": True, "role": "owner"}
    if repo["visibility"] in ("public", "internal"):
        res["view"] = True
    if repo["owner_type"] == "org":
        r = org_role(conn, repo["owner_id"], uid)
        if r == "owner":
            return {"view": True, "write": True, "admin": True, "role": "owner"}
        if r == "admin":
            return {"view": True, "write": True, "admin": True, "role": "admin"}
        if r == "developer":
            res["view"] = True
            res["write"] = True
        elif r == "readonly":
            res["view"] = True
    m = conn.execute("SELECT role FROM repo_members WHERE repo_id=? AND user_id=?",
                     (repo["id"], uid)).fetchone()
    if m:                                     # 仓库级单独授权可叠加
        res["view"] = True
        if m["role"] == "admin":
            return {"view": True, "write": True, "admin": True, "role": "admin"}
        if m["role"] == "developer":
            res["write"] = True
    return res'''),
    ("h2", "3.8 合并请求、文件租约锁与并发控制"),
    ("p", "合并请求把“分支修改 → 审核 → 合并”固化为可追溯的流程：创建时校验源分支与目标分支均已存在、用户具有写权限，并通知仓库管理员；审核事件（评论、通过、驳回）追加到 pr_events 表；驳回必须填写修改意见；合并时要求请求处于 open 状态、存在至少一条 approve 事件且操作者是仓库管理员，然后调用 merge_base 与 three_way_merge 计算合并结果，无冲突时创建双父合并提交并更新目标分支头，有冲突则返回 409 与冲突文件列表。"),
    ("code", "代码 3-10 合并请求审核与三方合并（server/app.py，有删节）",
     '''@app.route("/api/repos/<int:rid>/pulls/<int:pid>/merge", methods=["POST"])
@login_required
def merge_pull(rid, pid):
    repo, acc = load_repo(rid, "view")
    require(acc["admin"], "只有仓库管理员可以合并", 403)
    row = g.db.execute("SELECT * FROM pull_requests WHERE id=? AND repo_id=?", (pid, rid)).fetchone()
    require(row is not None, "合并请求不存在", 404)
    require(row["status"] == "open", "该合并请求已结束，不能重复合并")
    approved = g.db.execute("SELECT 1 FROM pr_events WHERE pr_id=? AND kind='approve' LIMIT 1", (pid,)).fetchone()
    require(approved is not None, "合并请求尚未通过管理员审核，请先审核通过后再合并")
    src = repo_logic.get_branch(g.db, rid, row["source_branch"])
    tgt = repo_logic.get_branch(g.db, rid, row["target_branch"])
    require(src is not None and tgt is not None, "分支不存在", 404)
    tgt_sha, src_sha = tgt["head_sha"], src["head_sha"]
    require(tgt_sha != src_sha, "目标分支已包含源分支的全部内容")
    base = repo_logic.merge_base(g.db, rid, tgt_sha, src_sha)        # 最近公共祖先
    base_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, base))
    ours_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, tgt_sha))
    theirs_m = repo_logic.commit_manifest(g.db, repo_logic.get_commit(g.db, rid, src_sha))
    merged, conflicts = repo_logic.three_way_merge(base_m, ours_m, theirs_m)
    if conflicts:                                 # 存在冲突：拒绝自动合并
        raise ApiError(409, "存在 %d 个冲突文件，无法自动合并，请先在源分支解决冲突" % len(conflicts),
                       conflicts=[c["path"] for c in conflicts])
    message = storage.clean_text(body().get("message"), 200) or ("合并请求 #%d：%s" % (pid, row["title"]))
    c = repo_logic.make_commit(g.db, rid, merged, message, g.user["id"], g.user["username"],
                               parent_sha=tgt_sha, parent2_sha=src_sha)     # 生成双父合并提交
    repo_logic.set_branch_head(g.db, rid, row["target_branch"], c["sha"])
    now = db.now_iso()
    g.db.execute("UPDATE pull_requests SET status='merged', merged_by=?, merged_at=?, merge_sha=?, updated_at=? WHERE id=?",
                 (g.user["id"], now, c["sha"], now, pid))
    g.db.execute("INSERT INTO pr_events(pr_id,author_id,kind,body,created_at) VALUES(?,?,?,?,?)",
                 (pid, g.user["id"], "merge", "已合并到 %s，生成提交 %s" % (row["target_branch"], c["sha"][:8]), now))
    g.db.commit()
    storage.notify(g.db, [row["author_id"]], "pr", "合并请求 #%d 已合并" % pid, row["title"])
    g.db.commit()
    return ok(merge_sha=c["sha"], pull_id=pid)'''),
    ("p", "文件租约锁用于避免多人在线编辑同一文档时相互覆盖。申请锁时若文件已被他人持有且未过期则返回 409 并提示持有人；提交、上传、编辑接口在写入前统一调用 check_lock；持有人提交成功后自动释放该文件的租约，也可在文件页主动释放；管理员同样不能绕过他人的有效租约。"),
    ("code", "代码 3-11 文件租约校验（server/app.py）",
     '''def check_lock(rid, path):
    """若文件被其他用户的租约锁定且未过期，拒绝写入。"""
    lock = g.db.execute(
        "SELECT l.*, u.username, u.display_name FROM locks l JOIN users u ON u.id=l.user_id "
        "WHERE l.repo_id=? AND l.path=? AND l.expires_at>?",
        (rid, path, db.now_iso())).fetchone()
    if lock and lock["user_id"] != g.user["id"] and not g.user["is_admin"]:
        raise ApiError(409, "文件「%s」正被 %s 编辑（租约至 %s），请稍后再试"
                       % (path, lock["display_name"] or lock["username"], lock["expires_at"][11:19] + " UTC"),
                       holder=lock["username"], path=path)'''),
    ("h2", "3.9 Web 前端单页应用"),
    ("p", "Web 前端使用 Hash 路由（#/repos/1/tree 等）实现单页应用，不依赖任何前端框架或打包工具。core.js 负责全局状态、api() 请求封装（自动附加 Bearer 令牌、统一处理 401 登出与错误提示）以及公共组件；preview.js 负责 Word、Excel、PPT、PDF、Markdown、CSV、图片等格式的预览渲染；pages.js 与 pages2.js 负责总览、组织、个人设置、通知、回收站、管理后台与只读分享页；repo.js 负责仓库的代码、提交、对比、合并请求、分支标签与设置页；boot.js 负责元信息加载、路由分发与登录守卫。"),
    ("p", "开发过程中曾出现一个典型的前端竞态问题：快速连续切换页面（例如连续点击多个文件）时，上一页较慢的接口响应返回后会把新页面覆盖回旧内容。修复方式是在路由入口处引入 Promise 链，把每次导航串行化——等待上一页的加载与渲染整体结束后再开始下一次导航，并用递增序号丢弃过期的响应。这一改动同时提高了自动化走查的稳定性。"),
    ("code", "代码 3-12 前端路由串行化，避免旧页面异步渲染覆盖新页面（web/js/boot.js）",
     '''let _routeSeq = 0;
let _routeChain = Promise.resolve();

/**
 * 路由入口：把每次导航串行化。
 * 快速连续切换页面（例如连续点击多个文件）时，上一页较慢的接口响应返回后
 * 可能把新页面覆盖回旧内容；这里等待上一页的加载与渲染整体结束后再处理下一次导航。
 */
function onRoute() {
  _routeChain = _routeChain.then(() => _routeOnce().catch(() => {}),
                                 () => _routeOnce().catch(() => {}));
  return _routeChain;
}

async function _routeOnce() {
  const seq = ++_routeSeq;
  const { path, query } = parseHash();
  const segs = splitHash(path);
  App.route = { name: segs[0] || 'dashboard', params: {}, query };
  try {
    if (segs[0] === 'share') {            // 只读分享页：匿名可访问，不经过登录守卫
      await pageShare(segs[1] || '', segs.slice(2), query);
      return;
    }
    if (!App.token) { navigate('#/login'); return; }
    if (!App.user) {
      try { await refreshMe(); } catch (e) { /* 下面统一判断 */ }
      if (seq !== _routeSeq) return;      // 过期响应直接丢弃
      if (!App.user) { logoutLocal(); navigate('#/login'); return; }
    }
    // ……按 segs 分发到总览 / 组织 / 仓库各标签页 / 后台 / 分享页
  } catch (e) {
    if (seq !== _routeSeq || (e && e.status === 401)) return;
    renderRouteError(e);
  }
}'''),
    ("h2", "3.10 桌面客户端"),
    ("p", "桌面客户端分为同步核心库 core.py 与界面 dochub_client.py 两层。核心库只依赖 requests 与标准库，实现了 .docgit 本地仓库元数据（当前分支、HEAD、已知提交与清单的缓存、对象库缓存、文件修改时间缓存）、克隆与初始化绑定、变更扫描、暂存提交、推送、拉取、冲突解决、同步状态计算和更新检查。界面层使用 Tkinter 实现自定义深蓝色侧栏与工作区视图，所有网络与磁盘操作都通过 run_async 投递到后台线程执行，结果经 queue.Queue 回到主线程由 after() 轮询处理，因此上传大文件或等待网络时界面不会卡死。"),
    ("p", "拉取分叉时的判断与冲突返回如代码 3-13 所示：三方合并后若存在冲突，逐一归类冲突原因，并把“未提交修改与远程改动重叠”的文件也列入冲突清单；此时函数直接返回 conflict 描述而不修改本地状态。用户在冲突对话框为每个文件选择“保留本地 / 采用远程 / 人工合并”后，resolve_conflicts 按决策重建合并清单（代码 3-14）：保留本地则采用本地哈希并恢复工作区文件；采用远程则写出远程内容；人工合并则把远程版本写入正式文件、把本地版本另存为 <文件名>.local-conflict 供用户手工比对，最后生成双父合并提交。"),
    ("code", "代码 3-13 拉取时的分叉判断与冲突归类（desktop/core.py，有删节）",
     '''    # 分叉：需要三方合并
    base_sha = repo.merge_base(local_head, remote_head)
    base_m = repo.commit_manifest(repo.get_commit(base_sha)) if base_sha else {}
    merged, conflicts = _three_way(base_m, ours_m, theirs_m)
    conflict_map = {c["path"]: c for c in conflicts}
    changed_remote = {p for p in set(base_m) | set(theirs_m)
                      if (base_m.get(p) or {}).get("hash") != (theirs_m.get(p) or {}).get("hash")}
    files = []
    for c in conflicts:
        reason = "both-modified"
        o, t, b = c["ours_hash"], c["theirs_hash"], c["base_hash"]
        if o is None and t is not None:
            reason = "modify-delete"      # 本地删除、远程修改
        elif o is not None and t is None:
            reason = "delete-modify"      # 本地修改、远程删除
        elif b is None:
            reason = "both-added"
        files.append(dict(c, reason=reason))
    # 未提交的本地修改与远程改动重叠，也视为冲突
    for p in sorted(changed_remote & set(dirty)):
        if p in conflict_map:
            continue
        files.append({"path": p, "reason": "dirty-vs-remote",
                      "ours_hash": (ours_m.get(p) or {}).get("hash"),
                      "theirs_hash": (theirs_m.get(p) or {}).get("hash"),
                      "base_hash": (base_m.get(p) or {}).get("hash"),
                      "dirty_status": dirty[p]["status"]})
    if files:
        # 存在冲突：不改动 HEAD 与工作区，把冲突清单交回界面逐文件决策
        return {"result": "conflict", "type": "merge", "remote_head": remote_head,
                "local_head": local_head, "base": base_sha, "files": files, "_merged": merged}
    # 无冲突：自动生成合并提交
    merge_c = _finalize_merge(repo, merged, local_head, remote_head, repo.config.get("user"))
    return {"result": "merged", "head": merge_c["sha"], "applied": len(changed_remote),
            "conflicts": [], "ahead": 1, "behind": 0}'''),
    ("code", "代码 3-14 冲突解决决策：保留本地 / 采用远程 / 人工合并（desktop/core.py，有删节）",
     '''def resolve_conflicts(repo, conflict, decisions, author_name):
    """按用户选择处理拉取冲突。decisions: {path: 'local' | 'remote' | 'manual'}

    - local ：保留本地内容（已提交的本地版本进入合并清单；未提交的本地修改保持为工作区修改）
    - remote：采用远程版本
    - manual：把远程版本写入正式文件、本地版本另存为 <文件名>.local-conflict
    """
    rtype, local_head, remote_head = conflict.get("type"), repo.state.get("head"), conflict["remote_head"]
    ours_m, theirs_m = repo.head_manifest(), repo.commit_manifest(repo.get_commit(remote_head))
    missing = [f["path"] for f in conflict["files"]
               if decisions.get(f["path"]) not in ("local", "remote", "manual")]
    if missing:
        raise ValueError("以下冲突文件尚未选择处理方式：%s" % "、".join(missing))
    # ……write_theirs(p) 写出远程内容；save_local_copy(p) 把本地版本另存为 .local-conflict
    if rtype == "ff":            # 快进但工作区脏文件冲突：只推进追踪头，不产生合并提交
        # ……按决策覆盖或保留工作区文件
        return {"result": "resolved", "head": remote_head, "merge": False, "files": conflict["files"], ...}
    # merge 类型：重建合并清单并应用用户决策
    base_sha = conflict.get("base")
    base_m = repo.commit_manifest(repo.get_commit(base_sha)) if base_sha else {}
    merged, _ = _three_way(base_m, ours_m, theirs_m)
    for f in conflict["files"]:
        p, d = f["path"], decisions[f["path"]]
        is_dirty = f.get("reason") == "dirty-vs-remote"
        oh = (ours_m.get(p) or {}).get("hash")
        if d == "local":         # 保留本地版本（脏文件则保留工作区未提交修改）
            if is_dirty:
                if oh is not None:
                    merged[p] = ours_m[p]
                else:
                    merged.pop(p, None)
            elif oh is not None:
                merged[p] = ours_m[p]
                # ……把本地对象内容写回工作区文件
            else:
                merged.pop(p, None)
        elif d == "remote":      # 采用远程版本
            th = write_theirs(p)
            if th is not None:
                merged[p] = {"hash": th, "size": len(repo.get_object(th) or b"")}
            else:
                merged.pop(p, None)
        elif d == "manual":      # 人工合并：远程写正式文件，本地另存 .local-conflict
            save_local_copy(p, from_disk=is_dirty)
            th = write_theirs(p)
            if th is not None:
                merged[p] = {"hash": th, "size": len(repo.get_object(th) or b"")}
            else:
                merged.pop(p, None)
    c = _finalize_merge(repo, merged, local_head, remote_head, author_name)
    return {"result": "resolved", "head": c["sha"], "merge": True,
            "files": conflict["files"], "manual_copies": manual_copies}'''),
    ("h2", "3.11 运维能力：审计、备份恢复与垃圾回收"),
    ("p", "系统在几乎每个写操作（注册、登录、创建仓库、提交、上传、推送、回滚、审核、合并、分享、备份、恢复、彻底删除等）后调用 storage.audit 写入审计日志，日志包含操作人、动作、仓库、详情、IP 与 UTC 时间，管理后台可按动作类型与操作人筛选并分页查看。备份采用“SQLite 在线备份 API + 对象库打包 zip”的方式：先把备份记录写入数据库，使快照本身包含这条记录；再用 conn.backup 生成一致性数据库副本；最后把 meta.db 与全部对象写入 zip。恢复时把备份中的对象按哈希合并回对象库（不丢失备份之后新增的对象），再用备份库覆盖当前元数据库。"),
    ("code", "代码 3-15 备份打包与恢复（server/backup.py，有删节）",
     '''def create_backup(conn, note=""):
    """把元数据库快照与全部对象打包为 zip 备份，返回备份记录。"""
    name = "backup-%s.zip" % datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(db.BACKUP_DIR, name)
    tmp_db = os.path.join(tempfile.mkdtemp(prefix="dhbak_"), "meta.db")
    created_at = db.now_iso()
    cur = conn.execute("INSERT INTO backups(name,size,note,created_at) VALUES(?,?,?,?)",
                       (name, 0, note or "定期备份", created_at))
    conn.commit()                           # 先登记记录，使快照包含这条备份信息
    dst = sqlite3.connect(tmp_db)
    conn.commit()
    conn.backup(dst)                        # SQLite 在线备份，得到一致性快照
    dst.close()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(tmp_db, "meta.db")
        for root, _dirs, files in os.walk(db.OBJECTS_DIR):
            for fn in files:
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, db.OBJECTS_DIR).replace("\\\\", "/")
                zf.write(fp, "objects/" + rel)
    size = os.path.getsize(path)
    conn.execute("UPDATE backups SET size=? WHERE id=?", (size, cur.lastrowid))
    db.set_setting(conn, "last_backup_at", db.now_iso())
    conn.commit()
    return conn.execute("SELECT * FROM backups WHERE id=?", (cur.lastrowid,)).fetchone()

def restore_backup(conn, name):
    """从 zip 备份恢复数据库与对象（对象按哈希合并，不会丢失备份之后的新对象）。"""
    path = os.path.join(db.BACKUP_DIR, os.path.basename(name or ""))
    tmp_dir = tempfile.mkdtemp(prefix="dhrestore_")
    try:
        with zipfile.ZipFile(path) as zf:
            zf.extractall(tmp_dir)
        # 1) 把备份中的对象按哈希合并回对象库
        # 2) 用备份库覆盖当前元数据库（sqlite3 backup API）
        src = sqlite3.connect(os.path.join(tmp_dir, "meta.db"))
        conn.commit()
        src.backup(conn)
        src.close()
        conn.execute("UPDATE backups SET size=? WHERE name=?", (os.path.getsize(path), name))
        conn.commit()
        return True
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)'''),
    ("p", "垃圾回收（GC）会扫描所有提交清单中引用的对象哈希，把对象库中未被任何提交引用的孤立对象以及 tmp 目录中长时间未完成的 .part 分片清理掉，并返还磁盘空间；它与回收站彻底删除、仓库清理配合，构成完整的存储回收链路。定时任务线程 BackupScheduler 每 60 秒唤醒一次，清理超过 30 天保留期的回收站仓库，并在距离上次备份超过设定间隔（默认 24 小时，可在后台修改）且已有数据时自动创建备份。"),
    ("h2", "3.12 关键难点与解决方案"),
    ("p", "实现过程中遇到的主要技术难点、解决思路与验证效果如表 3-2 所示。"),
    ("table", "表 3-2 关键难点与解决方案", ["难点", "解决方案", "验证方式"], [
        ["二进制文档无法逐行比较", "按格式抽取结构化中间表示（段落、表格、工作表、幻灯片），再在其上做序列对齐与逐单元格比较", "13 个两版测试文档的差异断言全部命中预期变化数"],
        ["相同文件内容重复占用空间", "SHA-256 内容寻址对象库，写入前判重；后台统计展示去重节省", "管理后台统计逻辑占用与磁盘占用、去重节省字节数"],
        ["提交可能被篡改或传坏", "提交 SHA 由元数据计算，推送时重算校验；对象上传后整体校验 SHA-256，不符删除并返回 422", "伪造提交被拒绝（400），哈希不符对象被拒绝并清理（422）"],
        ["大文件上传中断", "256KB 分块 + 服务端 .part 临时文件 + 偏移核对（resync）+ 客户端重试续传；下载支持 Range 206", "1.56MB 大文件模拟中断后续传成功，Range 偏移内容一致"],
        ["远程并发修改导致覆盖", "推送时服务端做快进校验；客户端区分快进、领先、落后与分叉；分叉时三方合并并返回冲突清单", "非快进推送返回 409；三种冲突类型与三种处理决策均有断言"],
        ["多人同时编辑同一文档", "文件编辑租约（默认 5 分钟），持锁期间他人提交返回 409，持有人提交后自动释放", "租约申请、冲突、过期、自动释放与主动释放断言"],
        ["快速切换页面时旧渲染覆盖新页面", "路由入口使用 Promise 链串行化，并用递增序号丢弃过期响应", "浏览器走查 99 项通过且无控制台/接口错误"],
        ["桌面端网络阻塞界面", "所有网络与磁盘操作放入后台线程，结果经 queue.Queue 与 after() 回到主线程", "GUI 自动化走查 31 项通过，窗口全程可交互"],
    ], [3.6, 7.6, 4.4]),
]
