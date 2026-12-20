import { groupedAllReports } from '@/lib/reports';
import { ReportsHubClient, type ReportHubGroup } from '@/components/ReportsHubClient';

export default function ReportsHubPage() {
  const groups: ReportHubGroup[] = groupedAllReports().map((g) => ({
    group: g.group,
    items: g.items.map((r) => ({
      slug: r.slug,
      title: r.title,
      description: r.description,
      group: r.group,
      kind: r.dateRange || r.singleDate ? 'tarihli' : r.statusFilter ? 'durumlu' : 'anlik',
    })),
  }));

  return <ReportsHubClient groups={groups} />;
}
