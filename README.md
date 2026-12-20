# DocHub — 类 GitHub 的多格式文档共享与版本管理系统

DocHub 是一个面向办公文档（Word / Excel / PowerPoint / PDF / Markdown / 文本 / CSV / 图片等）的**多格式文档共享与版本管理平台**：像 GitHub 管理代码一样管理办公文档，提供仓库、提交历史、分支与标签、跨格式差异对比、合并请求审核与三方合并、评论与通知、只读分享链接、文件编辑租约锁、审计日志、备份恢复，以及带断点续传与冲突处理的桌面同步客户端。

- 服务端：Python + Flask + SQLite + 本地内容寻址对象库（零外部服务依赖）
- Web 端：原生 JavaScript 单页应用（Hash 路由）+ 定制 CSS 设计系统
- 桌面端：Python 标准库 Tkinter 客户端（`desktop/dochub_client.py`），核心同步逻辑独立为 `desktop/core.py`，可打包为单文件 `DocHubClient.exe`
- 存储模型：SHA-256 内容寻址对象去重 + 清单快照 + 带双父的提交 DAG

---

## 一、功能总览

| 模块 | 说明 |
| --- | --- |
| 账号与认证 | 注册 / 登录 / 退出、个人资料与密码修改、个人访问令牌（创建时完整展示一次，列表脱敏，可吊销）、Bearer Token 鉴权 |
| 组织与权限 | 组织所有者 / 管理员 / 开发者 / 只读成员四级角色；仓库可见性 私有 / 内部可见 / 公开；仓库成员单独授权；只读成员不可提交；管理员才能删除仓库与合并请求 |
| 仓库管理 | 新建（个人或组织名下）、编辑、归档、删除到回收站（保留 30 天，可恢复 / 彻底删除）、默认分支设置 |
| 多格式解析与预览 | Word（段落 / 标题 / 表格）、Excel（多工作表行列）、PowerPoint（逐页标题 / 要点 / 表格）、PDF（内嵌预览 + 文本抽取）、Markdown、纯文本、CSV、PNG/SVG 图片；旧版 `.doc/.xls/.ppt` 降级为字符串抽取预览；其余二进制提供基本信息 |
| 跨格式差异对比 | 文本行级；CSV 行 / 单元格级；Word 段落级（段内字符高亮）+ 表格单元格差异；Excel 工作表与单元格级（高亮变化单元格）；PPT 逐页比对（新增 / 删除 / 修改页及行级差异）；PDF / 图片 / 二进制基本信息对比（哈希、大小变化） |
| 版本管理 | 任意两个提交 / 分支 / 标签对比；提交历史分页；文件版本历史；单文件回滚与整分支回滚（生成新提交，不破坏历史）；标签、分支创建与删除 |
| 协作 | 文件 / 提交评论；分支 → 合并请求（PR）→ 管理员审核（通过 / 驳回必须填写意见）→ 三方合并生成双父提交；冲突返回 409 并列出冲突文件；通知中心（评论、审核、合并、推送、权限变更） |
| 并发控制 | 在线编辑租约锁（默认 5 分钟，持有人提交后自动释放，他人持锁期间提交被拒绝 409） |
| 分享 | 整个仓库或单个文档生成只读分享链接；权限分“仅在线查看（read）”与“允许下载（download）”；可设有效期与撤销；过期返回 410 |
| 审计与运维 | 全量操作审计日志（按操作类型 / 操作人筛选、分页）；管理后台统计（格式分布、仓库占用、去重节省）；垃圾回收（回收孤立对象与临时分片）；备份（SQLite 在线备份 + 全部对象打包 zip）与恢复；定时备份线程 |
| Web 在线编辑 | TXT / Markdown / CSV 在线编辑并生成提交，支持 Ctrl+S，多人协作时自动申请与校验租约锁 |
| 桌面客户端 | 登录 / 令牌登录、远程仓库列表、克隆、本地文件夹初始化绑定、2 秒自动扫描变更、勾选暂存提交、推送、拉取、三方合并、冲突逐文件处理（保留本地 / 采用远程 / 人工合并 `.local-conflict`）、本地提交历史、检查更新 |

---

## 二、目录结构

```
DocHub/
├── server/                 服务端（Flask）
│   ├── app.py              路由与接口（约 80 个 REST 接口）
│   ├── db.py               SQLite 连接、建表、设置、时间工具
│   ├── storage.py          内容寻址对象库、清单读写、路径规范化、通知与审计
│   ├── auth.py             密码哈希（PBKDF2）、令牌、权限模型（repo_access）
│   ├── parsers.py          格式识别与多格式解析器
│   ├── diffing.py          跨格式差异引擎（line / row-cell / paragraph / sheet-cell / slide / binary）
│   ├── repo_logic.py       提交 DAG、清单、分支标签、三方合并与快进校验
│   ├── backup.py           zip 备份 / 恢复、定时备份调度器
│   ├── requirements.txt    服务端 Python 依赖
│   └── data/               默认运行数据目录（meta.db、objects/、backups/，首次运行自动创建）
├── web/                    Web 前端（原生 JS SPA）
│   ├── index.html
│   ├── css/style.css       定制设计系统
│   └── js/                 core.js / preview.js / pages.js / repo.js / pages2.js / boot.js
├── desktop/                桌面客户端
│   ├── core.py             同步核心库（克隆、扫描、提交、推送、拉取、冲突、断点续传、更新检查）
│   ├── dochub_client.py    Tkinter GUI 客户端
│   ├── build.bat           PyInstaller 一键打包脚本
│   └── dist/DocHubClient.exe  打包产物（单文件，约 18 MB）
├── tests/                  自动化测试与演示工具
│   ├── fixtures.py         13 个 v1/v2 两版多格式测试文档生成器
│   ├── test_e2e.py         端到端测试（209 项断言，覆盖后端与桌面核心库）
│   ├── run_e2e.ps1         一键启动测试服务并运行 test_e2e.py
│   ├── smoke_api.py        接口冒烟脚本
│   ├── seed_demo.py        演示数据填充脚本（账号、组织、仓库、PR、分享、备份）
│   ├── ui_walkthrough.py   Web 前端浏览器走查（99 项，含控制台 / 接口错误监测）
│   ├── ui_desktop.py       桌面客户端 GUI 自动化走查 + 截图（31 项）
│   └── take_screenshots.py Web 端 40 张运行截图脚本
└── docs/
    ├── test_log.txt        第 13 轮端到端测试完整日志（209 通过 / 0 失败）
    ├── demo_seed.json      演示数据摘要（仓库 ID、分享令牌等）
    └── screenshots/        运行截图（Web 40 张 + 桌面端 12 张）
```

---

## 三、快速开始

### 1. 环境要求

- Windows 10/11（本项目在 Windows + PowerShell 5.1 下开发与验证；服务端本身跨平台）
- Python 3.9+（开发环境为 Python 3.13）
- 现代浏览器（Chrome / Edge）

### 2. 启动服务端

```powershell
cd F:\程序设计作业\DocHub\server
python -m pip install -r requirements.txt      # 安装 Flask、python-docx、openpyxl、python-pptx、PyMuPDF、Pillow、requests
python -X utf8 app.py
```

启动后访问 <http://127.0.0.1:8686>。首次运行会在 `server/data` 自动建库，**第一个注册的账号自动成为系统管理员**。

- 可用环境变量：`DOCHUB_PORT`（默认 8686）、`DOCHUB_HOST`（默认 0.0.0.0）、`DOCHUB_DATA`（默认 `server/data`）

### 3. 演示账号与演示数据

| 用户名 | 姓名 | 身份 |
| --- | --- | --- |
| `zhangwei` | 张伟 | 系统管理员（课程协作团队所有者） |
| `lina` | 李娜 | 系统管理员（组织管理员） |
| `wangqiang` | 王强 | 开发者 |
| `chenjing` | 陈静 | 只读成员 |

密码均为 `DocHub@2026`。

交付时 `server/data` 已预置一套完整的演示数据（由 `tests/seed_demo.py` 生成，并经桌面客户端同步流程推进）：

- 组织「课程协作团队（course-team）」及上述 4 名成员
- 私有仓库 `course-team/course-design`：13 个多格式文档（v1 → v2 两次版本）、标签 `v1.0` / `v2.0`、5 个分支、4 个合并请求（已合并 / 已通过待合并 / 已通过但存在冲突 / 已关闭）、分支评论、文件评论与提交评论、2 条分享链接（仓库只读、单文件可下载）
- 公开仓库 `zhangwei/course-notes`、已归档仓库 `course-team/graduation-thesis`、回收站仓库 `zhangwei/old-materials`
- 1 份初始备份与完整审计日志

如需从零重建演示数据：

```powershell
# 停止服务，清空 server/data 后重新启动服务，再执行：
cd F:\程序设计作业\DocHub\tests
python -X utf8 seed_demo.py            # 默认连接 http://127.0.0.1:8686
```

### 4. 运行桌面客户端

```powershell
# 方式一：直接运行源码
cd F:\程序设计作业\DocHub\desktop
python -X utf8 dochub_client.py

# 方式二：运行已打包的单文件客户端
F:\程序设计作业\DocHub\desktop\dist\DocHubClient.exe
```

登录时填写服务器地址（默认 `http://127.0.0.1:8686`）、用户名与密码，或粘贴在 Web 端「个人设置 → 个人访问令牌」生成的令牌。Web 端启动后也可通过 `http://127.0.0.1:8686/api/client/download` 下载该安装包。

重新打包客户端：

```bat
cd F:\程序设计作业\DocHub\desktop
build.bat
```

---

## 四、测试与验证

所有测试均在真实服务进程上运行，未做任何模拟接口。

| 测试 | 命令 | 规模 | 最近结果 |
| --- | --- | --- | --- |
| 端到端测试（后端 + 桌面核心库） | `& 'F:\程序设计作业\DocHub\tests\run_e2e.ps1' -Tag 'r13'` | 209 项断言 | **209 通过 / 0 失败** |
| Web 前端浏览器走查 | `python -X utf8 tests\ui_walkthrough.py` | 99 项检查 | **99 通过 / 0 失败，0 控制台/接口错误** |
| 桌面客户端 GUI 自动化 | `python -X utf8 tests\ui_desktop.py` | 31 项检查 | **31 通过 / 0 失败** |
| 截图生成 | `python -X utf8 tests\take_screenshots.py` | 40 张 | 全部生成 |

端到端测试覆盖：认证与令牌、组织角色、仓库权限与可见性、回收站、解析与预览、v2 提交与各类格式差异、反向对比、标签 / 分支 / 回滚、租约锁、合并请求审核与三方合并及冲突 / 驳回 / 关闭、评论通知、分享（只读 / 下载 / 撤销 / 过期 410）、仓库归档、桌面客户端克隆 / 暂存提交 / 推送 / 非快进拒绝 / 冲突保留本地 / 快进脏文件冲突 / 人工合并 / 初始化绑定 / 1.56 MB 大文件模拟断点续传 / Range 206 / 本地 `.part` 续传 / 伪造提交拒绝、后台统计 / 日志 / 用户管理 / 备份恢复 / GC / 元信息 / 健康检查。

`ui_desktop.py` 会在 Windows 桌面会话中真实创建客户端窗口，自动完成：登录 → 远程仓库列表 → 克隆 → 本地修改自动识别 → 勾选提交 → 推送 → 提交历史 → 模拟远程并发修改 → 推送被拒绝 → 拉取冲突弹窗 → 逐文件选择“人工合并” → `.local-conflict` 副本校验 → 双父合并提交 → 推送 → 设置与更新检查 → 退出登录与无效令牌提示，并在各阶段截图。

> 说明：`ui_walkthrough.py`、`ui_desktop.py` 会读写演示服务上的数据（桌面走查会向 `course-design` 推送“桌面客户端”提交）。对演示数据做破坏性试验后，请按“快速开始 → 从零重建演示数据”重新生成。

---

## 五、核心设计要点

### 1. 版本模型（内容寻址 + 清单快照 + 提交 DAG）

- 每个文件内容按 SHA-256 哈希存放于 `data/objects/<前两位>/<哈希>`，相同内容只存一份，天然去重（管理后台展示“去重节省空间”）。
- 一次提交对应一份**清单（manifest）**：`{路径: {hash, size}}`，清单本身也序列化为规范 JSON 存为对象。
- 提交 SHA = `sha1(父提交\n第二父\n清单哈希\n作者\n创建时间\n提交说明)`，天然防篡改；合并提交带两个父提交，形成 DAG。
- 分支和标签只是指向提交的引用；回滚通过“用旧版本文件生成新提交”实现，不重写历史。

### 2. 多格式差异引擎（`server/diffing.py`）

| 格式 | 抽取模型 | 差异粒度 |
| --- | --- | --- |
| txt / markdown | 行列表 | 文本行级 `equal / add / del / mod`，修改行带段内字符级高亮 |
| csv | 行 × 单元格 | 行级新增 / 删除 / 修改，修改行标出变化列 |
| docx | 段落块（含标题级别）+ 表格块 | 段落级 diff + 表格逐单元格新旧对照 + 表格增删 |
| xlsx | 工作表 → 行 × 单元格 | 工作表新增 / 删除 / 变更，变更单元格高亮（`旧值 → 新值`） |
| pptx | 幻灯片（标题 + 要点 + 表格） | 逐页比对：页面新增 / 删除 / 修改及页内行级差异 |
| pdf / 图片 / 旧版 doc/xls/ppt / 其它二进制 | 元信息 | 基本信息对比（A/B 哈希前缀、大小差、是否相同） |

### 3. 同步协议（Web 与桌面客户端共用）

- **对象校验**：`POST /objects/check` 批量询问服务器缺失对象；`POST /objects/upload?hash=&offset=&size=` 分块上传（256 KB/块），服务端写入 `.part` 临时文件，支持任意偏移续传，完成后校验 SHA-256，不符返回 422。
- **下载续传**：`GET /objects/<hash>` 支持 `Range` → 206；客户端本地 `.part` 保留已下载部分，失败按序重试并校验哈希。
- **推送**：`POST /push` 按父先子后顺序推送提交记录；服务端校验每个提交的 SHA、作者、清单与对象是否存在，最终校验 `is_ancestor(旧头, 新头)`，非快进返回 409 `non-fast-forward`。
- **拉取**：本地先取 `sync/refs`，快进则直接更新工作区；分叉则基于 merge-base 做三方合并；若有冲突不修改工作区，返回冲突清单交给用户逐文件决策。
- **冲突处理**：
  - `local`：保留本地内容（已提交的本地版本进入合并清单；未提交的修改保持为工作区变更）
  - `remote`：采用远程版本
  - `manual`：正式文件写远程版本，本地版本另存为 `<文件名>.local-conflict`
  - 决策完成后生成双父合并提交（快进脏文件冲突则不产生合并提交），随后可正常推送。

### 4. 权限模型

- 系统级：`is_admin` 可进入管理后台（统计、用户、仓库、日志、GC、备份恢复、设置）。
- 组织级：`owner > admin > developer > readonly`。
- 仓库级：`repo_access()` 综合仓库所有者、组织角色、仓库成员角色计算 `view / write / admin` 三个能力位；仓库可见性 `private / internal / public` 控制非成员可见性。
- 文件租约锁：持锁期间只有持有人可提交该文件；管理员也不能绕过；租约到期自动失效。

### 5. 安全与数据保护

- 密码 PBKDF2-HMAC-SHA256 加盐存储；个人访问令牌使用密码学安全随机数生成（dh_ 前缀），列表仅显示脱敏值并可随时吊销。
- 所有仓库内路径经 `normalize_path` 规范化，拒绝 `..`、绝对路径与非法字符，防止目录穿越。
- 分享令牌使用 `secrets.token_urlsafe` 生成；撤销、过期（410）与权限（read 不可下载）在服务端强制校验。
- 备份为 zip（SQLite 在线 backup + 全部对象与清单），恢复前校验包结构，恢复后修正对象大小统计。

---

## 六、交付物清单

| 交付物 | 位置 |
| --- | --- |
| 课程报告（Word） | `F:\程序设计作业\学号_姓名_类GitHub的多格式文档共享与版本管理系统设计与实现.docx`（正文中【学号】【姓名】为待填占位符） |
| 演示视频 | `F:\程序设计作业\DocHub-演示视频.mp4`（以及分段的 Web 端、桌面客户端录屏） |
| 源代码与可执行程序 | `F:\程序设计作业\DocHub\`（含 `desktop\dist\DocHubClient.exe`） |
| 运行截图 | `DocHub\docs\screenshots\`（Web 40 张 + 桌面端 12 张） |
| 测试记录 | `DocHub\docs\test_log.txt`（端到端 209 项）及本 README 第四节 |
| 演示数据 | `DocHub\server\data\`（开箱即用的账号、仓库、PR、分享、备份） |

> 仓库内另附报告与演示视频副本：`docs/课程设计报告.docx`、`docs/DocHub-演示视频.mp4`；GitHub 仓库地址：<https://github.com/tooxtox/docHub-course-design>。

---

## 七、已知边界

- 旧版二进制格式（`.doc / .xls / .ppt`）不解析内部结构，仅做可见字符串粗略抽取与完整快照版本管理；差异对比按二进制元信息处理。
- PDF 预览使用浏览器内置阅读器（内嵌 iframe），同时抽取前 5 页文本；PDF 差异为基本信息对比 + 文本差异辅助，不做版面级比对。
- Web 端在线编辑仅支持纯文本类格式（TXT / Markdown / CSV）；Word / Excel / PPT 等富文本格式请下载编辑后上传或使用桌面客户端同步。
- 桌面客户端一次绑定一个分支（默认分支），不支持在客户端内切换分支。
- 演示环境为单机 SQLite，适合课程设计与小团队使用（数百个仓库、GB 级对象量级）。
