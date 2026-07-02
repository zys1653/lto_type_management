# 项目说明

## 项目目标

本项目是一个本地 LTO 磁带离线管理软件。它不直接控制磁带机，而是读取第三方软件生成的 LTFS `.schema` XML 索引，将磁带目录结构保存到 SQLite 数据库，便于脱机查看和维护磁带库存字段。

## 基本结构

- `src/lto_manager/parser.py`：只负责解析 LTFS XML。入口是 `parse_ltfs_schema(path)`，输出 `ParsedTape` 和递归 `ParsedNode`。
- `src/lto_manager/db.py`：负责 SQLite schema、磁带元数据、文件节点导入和查询。默认数据库是 `data/lto_manager.sqlite3`。
- `src/lto_manager/ui.py`：Tkinter GUI。总览页管理磁带记录，详情窗口显示目录树和文件列表。
- `src/lto_manager/app.py`：创建数据库连接并启动 GUI。
- `tests/test_parser.py`：解析器基础测试，包含用户提供的示例 `.schema` 文件 smoke test。

## 工作原理

1. 用户通过 GUI 选择 `.schema` 文件。
2. `parser.py` 使用 `xml.etree.ElementTree` 读取 `<ltfsindex>`。
3. 根 `<directory>` 的 `<name>` 作为默认磁带编号，例如 `HLJ113L5`。
4. 目录和文件从 `<directory><contents>` 递归读取。
5. 文件大小使用 `<length>`，时间字段和 `fileuid` 按索引原文保存。
6. `db.py` 将磁带信息写入 `tapes`，将树结构写入 `file_nodes`。
7. 详情窗口按需加载目录子节点，避免一次性展开大型索引导致界面卡顿。

## 维护约定

- 不提交 `data/` 下的运行数据库。
- 不引入第三方依赖，除非明确需要更强 UI 或打包能力。
- 如果未来实现源文件夹对比，应新增独立扫描模块，不要把扫描逻辑混入 LTFS 解析器。
- 如果索引中中文名已经乱码，当前版本按索引原文显示，不自动猜编码。
