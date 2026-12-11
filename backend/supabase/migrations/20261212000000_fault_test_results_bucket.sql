-- Bucket for labelled fault-test uploads from Windows laptops (eval/run_windows.ps1).
-- The public publishable key may only ADD csv/html/json files directly under windows/; it cannot read, list,
-- overwrite or delete. The backend reads them with the secret key (python eval/fault_test.py fetch).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fault-test-results', 'fault-test-results', false, 20971520, array['text/csv', 'text/html', 'application/json'])
on conflict (id) do update set public = false, file_size_limit = 20971520, allowed_mime_types = array['text/csv', 'text/html', 'application/json'];

drop policy if exists "fault test uploads: add only, windows folder" on storage.objects;
create policy "fault test uploads: add only, windows folder"
on storage.objects for insert
to anon
with check (
  bucket_id = 'fault-test-results'
  and (storage.foldername(name))[1] = 'windows'
  and array_length(storage.foldername(name), 1) = 1
  and (lower(storage.extension(name)) in ('csv', 'html', 'json'))
);
