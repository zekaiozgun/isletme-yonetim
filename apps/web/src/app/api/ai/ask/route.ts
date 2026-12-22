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
    return NextResponse.json(
      { detail: text || 'Sürü Asistanı yanıt üretemedi.' },
      { status: response.status || 502 },
    );
  }
}
