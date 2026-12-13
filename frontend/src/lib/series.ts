/** The lines of each live chart: key in GET /telemetry/history, name, unit and colour. */
import type { HistoryPoint } from '../api/types';

export interface Series {
  key: keyof HistoryPoint;
  name: string;
  unit: string;
  color: string;
}

export const SERIES: Record<string, Series[]> = {
  cpu: [{ key: 'cpu_percent', name: 'CPU', unit: '%', color: 'var(--chart-1)' }],
  memory: [
    { key: 'memory_percent', name: 'Memory', unit: '%', color: 'var(--chart-2)' },
    { key: 'swap_percent', name: 'Swap', unit: '%', color: 'var(--chart-4)' },
  ],
  disk: [
    { key: 'disk_read_mbps', name: 'Read', unit: 'MB/s', color: 'var(--chart-1)' },
    { key: 'disk_write_mbps', name: 'Write', unit: 'MB/s', color: 'var(--chart-3)' },
  ],
  network: [
    { key: 'network_rx_mbps', name: 'Received', unit: 'MB/s', color: 'var(--chart-1)' },
    { key: 'network_tx_mbps', name: 'Sent', unit: 'MB/s', color: 'var(--chart-3)' },
  ],
};
