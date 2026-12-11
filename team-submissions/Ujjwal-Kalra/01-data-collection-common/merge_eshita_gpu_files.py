"""
Merges Eshita's two Windows files into one (run on Sep 5, 2026).
Keeps every non-GPU row from ESHITA_EXCEPT_GPU.csv and replaces its old
gpu_intensive rows with the re-collected rows from "ESHITA GPU ONLY.csv".
Output: ESHITA_MERGED_FINAL.csv (later used as WINDOWS_ESHITA.csv).
"""
import csv

with open('ESHITA_EXCEPT_GPU.csv', newline='', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    except_gpu_rows = list(reader)

with open('ESHITA GPU ONLY.csv', newline='', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    gpu_only_rows = list(reader)

fieldnames = list(gpu_only_rows[0].keys())  # 28 cols, includes gpu_percent in right spot

kept = [r for r in except_gpu_rows if r['workload_type'] != 'gpu_intensive']
removed_count = len(except_gpu_rows) - len(kept)
print('kept non-gpu rows:', len(kept))
print('removed old gpu_intensive rows:', removed_count)
print('new gpu_intensive rows to insert:', len(gpu_only_rows))

merged = kept + gpu_only_rows

out_path = 'ESHITA_MERGED_FINAL.csv'
with open(out_path, 'w', newline='', encoding='utf-8') as out_f:
    writer = csv.DictWriter(out_f, fieldnames=fieldnames)
    writer.writeheader()
    for r in merged:
        row = {k: r.get(k, '') for k in fieldnames}
        writer.writerow(row)

print('total rows written:', len(merged))
print('output:', out_path)
