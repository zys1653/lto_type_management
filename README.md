# LTO 磁带离线管理

一个本地运行的 LTO 磁带离线索引管理工具，用于维护磁带库存信息，并读取 LTFSCopyGUI/LTFS 生成的 `.schema` 索引文件，在没有挂载磁带的情况下查看磁带文件结构。

## 功能

- 磁带总览：磁带编号、LTO 类型、剩余空间、上次备份日期、LOSS、索引更新时间、文件数和总文件大小。
- 手动维护：新增、编辑、删除磁带记录。
- 索引导入：选择 `.schema` 文件后自动解析并保存到本地 SQLite 数据库。
- 离线详情：用类似文件管理器的左侧目录树和右侧列表查看磁带内容。

本版本不包含源文件夹差异扫描功能。

## 运行方式

在项目根目录运行：

```powershell
python -m src.lto_manager
```

首次运行会自动创建本地数据库：

```text
data/lto_manager.sqlite3
```

`data/` 目录是运行数据，不会提交到 Git。

## 使用流程

1. 启动程序。
2. 点击“添加磁带(导入索引)”。
3. 选择 LTFSCopyGUI 或 LTFS 工具生成的 `.schema` 文件。
4. 导入完成后，在总览中选择磁带。
5. 点击“详细信息”或双击磁带行，查看目录树和文件列表。
6. 需要维护剩余空间、LOSS 或上次备份日期时，选择磁带后点击“编辑”。

如果再次导入同一磁带编号的索引，程序会提示是否覆盖文件结构和索引元数据。覆盖不会清空手动维护的磁带类型、剩余空间、上次备份日期和 LOSS。

## 测试

运行：

```powershell
python -m unittest
```

如果本机存在示例索引文件，测试会验证示例文件能解析出 `HLJ113L5`、generation、volume UUID、更新时间和文件统计。

## 目录说明

```text
src/lto_manager/app.py       程序入口
src/lto_manager/parser.py    LTFS .schema XML 解析
src/lto_manager/db.py        SQLite 数据库读写
src/lto_manager/ui.py        Tkinter 图形界面
tests/test_parser.py         解析器测试
```
