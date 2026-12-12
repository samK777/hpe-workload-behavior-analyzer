"""
Merges every member's collected data into ALL_MERGED_FINAL.csv (run on Sep 6, 2026).
Inputs: MAC_SAMRIDDHI, MAC_UJJWAL, WINDOWS_ARSHITA, WINDOWS_ASHISH,
WINDOWS_AVICHAL, WINDOWS_ESHITA, WINDOWS_UJJWAL (.csv). gpu_percent stays empty
for Mac rows (no made-up values). This file is the input to preprocess.py.
"""
import csv

files = ['MAC_SAMRIDDHI.csv','MAC_UJJWAL.csv','WINDOWS_ARSHITA.csv','WINDOWS_ASHISH.csv','WINDOWS_AVICHAL.csv','WINDOWS_ESHITA.csv','WINDOWS_UJJWAL.csv']

# canonical fieldnames: use a Windows file's header (has gpu_percent in right spot)
with open('WINDOWS_ESHITA.csv', newline='', encoding='utf-8') as f:
    fieldnames = csv.DictReader(f).fieldnames

out_path = 'ALL_MERGED_FINAL.csv'
total = 0
per_file_counts = {}
with open(out_path, 'w', newline='', encoding='utf-8') as out_f:
    writer = csv.DictWriter(out_f, fieldnames=fieldnames)
    writer.writeheader()
    for fn in files:
        n = 0
        with open(fn, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                out_row = {k: row.get(k, '') for k in fieldnames}
                # gpu_percent stays '' (empty) for mac rows where key absent - no fabrication
                writer.writerow(out_row)
                n += 1
                total += 1
        per_file_counts[fn] = n

print('per-file row counts written:', per_file_counts)
print('total rows written:', total)
