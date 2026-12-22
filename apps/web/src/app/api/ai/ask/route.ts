import { NextRequest, NextResponse } from 'next/server';
import { API_URL, getAuthHeader } from '@/lib/api';

/**
 * Tarayıcıdan gelen Sürü Asistanı sorularını httpOnly oturum cookie'sindeki
 * JWT ile birlikte backend'in /ai/ask uç noktasına güvenli şekilde iletir.
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  const body = await request.text();
  const authHeader = await getAuthHeader();

  let response: Response;
  try {
    response = await fetch(`${API_URL}/ai/ask`, {
      method: 'POST',
      headers: { ...authHeader, 'Content-Type': 'application/json' },
      body,
      cache: 'no-store',
    });
  } catch {
    return NextResponse.json({ detail: 'API sunucusuna ulaşılamadı.' }, { status: 502 });
  }

  const text = await response.text();
  try {
    const json = JSON.parse(text);
    return NextResponse.json(json, { status: response.status });
  } catch {
    const fallback =
      response.status === 502 || response.status === 503 || response.status === 504
        ? `Sunucu şu an uyanıyor veya güncelleniyor (HTTP ${response.status}). 10-15 saniye sonra tekrar deneyin.`
        : `Sürü Asistanı beklenmeyen yanıt döndü (HTTP ${response.status}).`;
    return NextResponse.json({ detail: fallback }, { status: response.status || 502 });
  }
}
