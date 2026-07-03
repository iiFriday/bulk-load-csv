# bulk-load-csv

一个 Python 示例项目：流式读取文献 CSV，并通过 Elasticsearch `_bulk` API 批量写入索引。

## CSV 导入

输入字段示例：

```csv
pmid,pub_year,title,abstracts,authors,pub_type
12345678,2024,"Title A","Abstract A","Alice;Bob","Journal Article"
12345679,2024,"Title B","Abstract B","Carol","Review"
12345680,bad_year,"Title C","Abstract C","Dave","Journal Article"
```

导入行为：

- 使用 `csv.DictReader` 流式读取 CSV，不会一次性把整个文件读进内存
- 将 `pub_year` 解析为整数；非数字值会被视为单行解析失败
- 将 `authors` 按 `;` 拆成数组
- 按批调用 Elasticsearch `_bulk` API，默认每批 500 条
- 使用 `pmid` 作为文档 `_id`，因此重复导入同一个文件会写到相同文档，结果保持幂等
- 单行解析失败时记录行号和原因，然后跳过该行，不影响其他行
- 文件读完后会提交最后一批不足 `batch_size` 的剩余数据
- 返回或打印成功条数、CSV 行级失败明细、bulk 写入失败明细

运行导入：

```bash
python3 -m bulk_load_csv --es-url http://localhost:9200 load publications.csv \
  --index publications \
  --batch-size 500
```

输出示例：

```json
{
  "succeeded": 2,
  "failed": 1,
  "row_failures": [
    {
      "line_number": 4,
      "reason": "pub_year must be an integer, got 'bad_year'"
    }
  ],
  "bulk_failures": []
}
```

## Bulk 部分失败怎么处理？

Elasticsearch `_bulk` API 可能返回 HTTP 200，但其中某些单条写入仍然失败。因此 loader 不只看顶层响应，而是逐条检查 `items[].index` 的结果。

处理策略：

- 成功的 item 会计入 `succeeded`
- 失败的 item 会写入 `bulk_failures`，包含文档 `pmid`、HTTP 状态码和 Elasticsearch 返回的错误原因
- loader 不会盲目重试所有失败项，因为有些失败是永久性的，例如 mapping 不匹配或文档格式错误
- 生产环境中可以根据 `bulk_failures` 做选择性重试：只重试 `429`、`502`、`503`、`504` 这类临时错误，并配合指数退避和最大重试次数
- 对于永久失败，建议写入 dead-letter 文件、表或队列，后续人工修复后再补偿导入

本实现使用 `index` 操作，并将 `_id` 固定为 `pmid`。因此即使重试整个 batch，已经成功写入的文档也只会被相同 `_id` 的文档覆盖，导入结果仍然幂等。

## Mapping 迁移：`pub_type` 从 text 改为 keyword

Elasticsearch 不能直接把已有字段从 `text` 原地改成 `keyword`。正确做法是创建一个 mapping 正确的新索引，把旧索引数据 reindex 过去，然后原子切换 alias。

运行迁移：

```bash
python3 -m bulk_load_csv --es-url http://localhost:9200 migrate-pub-type \
  --alias publications \
  --old-index publications_v1 \
  --new-index publications_v2
```

迁移流程：

1. 创建 `publications_v2`，其中 `pub_type` 类型为 `keyword`
2. 调用 `_reindex`，把 `publications_v1` 的数据搬到 `publications_v2`
3. 调用 `_aliases`，在同一个请求中从旧索引移除 alias，并把 alias 加到新索引
4. 打印搬运的文档数

## 测试

```bash
python3 -m unittest discover -s tests
```
