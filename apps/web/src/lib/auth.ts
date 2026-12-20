'use server';

import { cookies } from 'next/headers';
import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';
import { apiDelete, apiPost, AUTH_COOKIE_NAME } from './api';

export type LoginFormState = { error?: string } | null;

interface LoginUser {
  id: number;
  username: string;
  full_name: string | null;
  role: 'YONETICI' | 'CALISAN';
}

interface LoginResponse {
  access_token: string;
  token_type: string;
  user: LoginUser;
}

// ~1 yil - kucuk, guvenilir bir ekip icin her seferinde sifre sorulmasin.
const COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24 * 365;

export async function loginAction(_prevState: LoginFormState, formData: FormData): Promise<LoginFormState> {
  const username = String(formData.get('username') ?? '').trim();
  const password = String(formData.get('password') ?? '');

  if (!username || !password) {
    return { error: 'Kullanıcı adı ve şifre gerekli.' };
  }

  const result = await apiPost<LoginResponse>('/auth/login', { username, password });
  if (result.error !== undefined) {
    return { error: result.error };
  }

  const cookieStore = await cookies();
  cookieStore.set(AUTH_COOKIE_NAME, result.data.access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    path: '/',
    maxAge: COOKIE_MAX_AGE_SECONDS,
  });

  redirect('/');
}

export async function logoutAction(): Promise<void> {
  const cookieStore = await cookies();
  // path'i loginAction'daki set() ile AYNI belirtmek sart - farkli path'te
  // silme cerezi yazilirsa tarayici orijinal (path: '/') cerezi eslesmez
  // sayip silmez, oturum acikta kalir.
  cookieStore.delete({ name: AUTH_COOKIE_NAME, path: '/' });
  redirect('/login');
}

export async function createUserAction(_prevState: LoginFormState, formData: FormData): Promise<LoginFormState> {
  const username = String(formData.get('username') ?? '').trim();
  const password = String(formData.get('password') ?? '');
  const fullNameRaw = String(formData.get('full_name') ?? '').trim();
  const role = String(formData.get('role') ?? 'CALISAN');

  if (!username || !password) {
    return { error: 'Kullanıcı adı ve şifre gerekli.' };
  }

  const result = await apiPost<{ id: number }>('/auth/users', {
    username,
    password,
    full_name: fullNameRaw || null,
    role,
  });
  if (result.error !== undefined) {
    return { error: result.error };
  }

  revalidatePath('/users');
  redirect('/users');
}

export async function deactivateUserAction(
  userId: number,
  _prevState: LoginFormState,
  _formData: FormData
): Promise<LoginFormState> {
  const result = await apiDelete(`/auth/users/${userId}`);
  if (result.error !== undefined) {
    return { error: result.error };
  }

  revalidatePath('/users');
  redirect('/users');
}

export async function activateUserAction(
  userId: number,
  _prevState: LoginFormState,
  _formData: FormData
): Promise<LoginFormState> {
  const result = await apiPost<{ id: number }>(`/auth/users/${userId}/activate`, {});
  if (result.error !== undefined) {
    return { error: result.error };
  }

  revalidatePath('/users');
  redirect('/users');
}

/** Kullanıcının kendi şifresini değiştirmesi - mevcut şifre API tarafında doğrulanır. */
export async function changePasswordAction(_prevState: LoginFormState, formData: FormData): Promise<LoginFormState> {
  const currentPassword = String(formData.get('current_password') ?? '');
  const newPassword = String(formData.get('new_password') ?? '');

  if (!currentPassword || !newPassword) {
    return { error: 'Mevcut şifre ve yeni şifre gerekli.' };
  }

  const result = await apiPost<{ id: number }>('/auth/me/change-password', {
    current_password: currentPassword,
    new_password: newPassword,
  });
  if (result.error !== undefined) {
    return { error: result.error };
  }

  // Sifre degisikligi tum acik oturumlari sonlandirdigi icin cerezi temizleyip giris ekranina yonlendir.
  const cookieStore = await cookies();
  cookieStore.delete({ name: AUTH_COOKIE_NAME, path: '/' });
  redirect('/login');
}

/** YONETICI'nin baska bir kullanicinin sifresini (mevcut sifreyi bilmeden) sifirlamasi. */
export async function resetUserPasswordAction(
  userId: number,
  _prevState: LoginFormState,
  formData: FormData
): Promise<LoginFormState> {
  const newPassword = String(formData.get('new_password') ?? '');

  if (!newPassword) {
    return { error: 'Yeni şifre gerekli.' };
  }

  const result = await apiPost<{ id: number }>(`/auth/users/${userId}/reset-password`, { new_password: newPassword });
  if (result.error !== undefined) {
    return { error: result.error };
  }

  revalidatePath('/users');
  redirect('/users');
}

/** YONETICI'nin bir kullanicinin tum cihazlardaki acik oturumlarini aninda kapatmasi. */
export async function revokeUserSessionsAction(
  userId: number,
  _prevState: LoginFormState,
  _formData: FormData
): Promise<LoginFormState> {
  const result = await apiPost<{ id: number }>(`/auth/users/${userId}/revoke-sessions`, {});
  if (result.error !== undefined) {
    return { error: result.error };
  }

  revalidatePath('/users');
  redirect('/users');
}
