import { NextResponse, type NextRequest } from 'next/server';
import { API_URL, getAuthHeader, type ApiRecord } from '@/lib/api';

export interface QuickAnimalSearchItem {
  id: string;
  tag_number: string;
  name: string | null;
  status_name: string | null;
}

export async function GET(request: NextRequest) {
  const q = (request.nextUrl.searchParams.get('q') ?? '').trim().toLocaleLowerCase('tr-TR');
  const authHeader = await getAuthHeader();

  if (!authHeader.Authorization) {
    return NextResponse.json({ error: 'Oturum gerekli' }, { status: 401 });
  }

  try {
    const [animalsRes, statusesRes] = await Promise.all([
      fetch(`${API_URL}/animals`, { cache: 'no-store', headers: authHeader }),
      fetch(`${API_URL}/animals/statuses`, { cache: 'no-store', headers: authHeader }),
    ]);

    if (animalsRes.status === 401) {
      return NextResponse.json({ error: 'Oturum süresi doldu' }, { status: 401 });
    }
    if (!animalsRes.ok) {
      return NextResponse.json({ items: [] });
    }

    const animals = (await animalsRes.json()) as ApiRecord[];
    const statuses = statusesRes.ok ? ((await statusesRes.json()) as ApiRecord[]) : [];
    const statusMap = new Map(statuses.map((s) => [String(s.id), String(s.name)]));

    const scored: { score: number; item: QuickAnimalSearchItem }[] = [];

    for (const animal of animals) {
      const tag = String(animal.tag_number ?? '');
      const name = animal.name ? String(animal.name) : null;
      const rfid = animal.rfid ? String(animal.rfid) : '';
      const statusName = animal.status_id !== undefined && animal.status_id !== null ? (statusMap.get(String(animal.status_id)) ?? null) : null;

      const tagLower = tag.toLocaleLowerCase('tr-TR');
      const nameLower = (name ?? '').toLocaleLowerCase('tr-TR');
      const rfidLower = rfid.toLocaleLowerCase('tr-TR');

      let score = 0;
      if (q === '') {
        score = statusName === 'Aktif' ? 2 : 1;
      } else if (tagLower === q) {
        score = 100;
      } else if (tagLower.endsWith(q)) {
        score = 90;
      } else if (tagLower.includes(q)) {
        score = 75;
      } else if (nameLower.includes(q)) {
        score = 60;
      } else if (rfidLower.includes(q)) {
        score = 50;
      } else {
        continue;
      }

      if (statusName === 'Aktif') score += 5;

      scored.push({
        score,
        item: {
          id: String(animal.id),
          tag_number: tag,
          name,
          status_name: statusName,
        },
      });
    }

    scored.sort((a, b) => b.score - a.score || a.item.tag_number.localeCompare(b.item.tag_number, 'tr-TR'));

    return NextResponse.json({
      items: scored.slice(0, 15).map((s) => s.item),
    });
  } catch {
    return NextResponse.json({ items: [] });
  }
}
