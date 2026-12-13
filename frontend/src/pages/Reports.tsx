import { ExternalLink, FileText } from 'lucide-react';
import { useDemoMode, useReports } from '../api/hooks';
import { reportUrl } from '../api/client';
import { Card, Empty, ErrorNote, PageHead, Skeleton } from '../components/ui';

const REPO_SEARCH = 'https://github.com/samK777/hpe-workload-behavior-analyzer/search?q=';

function title(name: string) {
  return name
    .replace(/\.pdf$/, '')
    .replace(/[-_]/g, ' ')
    .replace(/\b(gmm|hdbscan|rca)\b/gi, (m) => m.toUpperCase())
    .replace(/^\w/, (c) => c.toUpperCase());
}

export default function Reports() {
  const { data, error, isLoading, refetch } = useReports();
  const demo = useDemoMode();
  return (
    <>
      <PageHead title="Reports" sub="The team's method reports and evidence, served by the backend." />
      <ErrorNote error={error} retry={refetch} />
      {isLoading ? (
        <Skeleton h={200} />
      ) : data?.reports.length ? (
        <div className="grid cols-3">
          {data.reports.map((r) => (
            <Card key={r.name}>
              <div className="row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start' }}>
                <FileText size={22} color="var(--brand)" aria-hidden style={{ flex: 'none' }} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600 }}>{title(r.name)}</div>
                  <div className="mono small muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {r.name}
                  </div>
                </div>
              </div>
              <div className="row mt">
                <a className="btn sm" href={demo ? REPO_SEARCH + encodeURIComponent(r.name) + '&type=code' : reportUrl(r.url)} target="_blank" rel="noreferrer">
                  {demo ? 'Find in repository' : 'Open PDF'} <ExternalLink size={12} />
                </a>
              </div>
            </Card>
          ))}
        </div>
      ) : (
        <Empty>No reports found.</Empty>
      )}
    </>
  );
}
