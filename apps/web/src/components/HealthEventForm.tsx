'use client';

import { useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import {
  createHealthEventAction,
  updateHealthEventAction,
  type HealthEventMedicationInput,
} from '@/lib/actions';
import { SearchableSelect } from '@/components/SearchableSelect';

interface AnimalOption {
  id: string;
  label: string;
}

interface LookupOption {
  id: number;
  name: string;
}

interface MedicationRow {
  key: number;
  medicationId: string;
  dosageAmount: string;
  dosageUnitId: string;
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyRow(key: number): MedicationRow {
  return { key, medicationId: '', dosageAmount: '', dosageUnitId: '' };
}

export interface HealthEventFormInitial {
  animalId: string;
  eventTypeId: string;
  eventDate: string;
  diseaseId: string;
  veterinarianNote: string;
  cost: string;
  note: string;
  medications: { medicationId: string; dosageAmount: string; dosageUnitId: string }[];
}

export function HealthEventForm({
  animals,
  eventTypes,
  diseases,
  medications,
  dosageUnits,
  eventId,
  initial,
  defaultAnimalId,
}: {
  animals: AnimalOption[];
  eventTypes: LookupOption[];
  diseases: LookupOption[];
  medications: LookupOption[];
  dosageUnits: LookupOption[];
  /** Belirtilirse form DÜZENLEME modunda çalışır (createHealthEventAction yerine
   * updateHealthEventAction çağrılır). */
  eventId?: string;
  initial?: HealthEventFormInitial;
  defaultAnimalId?: string;
}) {
  const router = useRouter();
  const [animalId, setAnimalId] = useState(initial?.animalId ?? defaultAnimalId ?? '');
  const [eventTypeId, setEventTypeId] = useState(initial?.eventTypeId ?? '');
  const [eventDate, setEventDate] = useState(initial?.eventDate ?? todayIso());
  const [diseaseId, setDiseaseId] = useState(initial?.diseaseId ?? '');
  const [veterinarianNote, setVeterinarianNote] = useState(initial?.veterinarianNote ?? '');
  const [cost, setCost] = useState(initial?.cost ?? '');
  const [note, setNote] = useState(initial?.note ?? '');
  const [rows, setRows] = useState<MedicationRow[]>(
    initial && initial.medications.length > 0
      ? initial.medications.map((med, index) => ({ key: index, ...med }))
      : []
  );
  const [nextKey, setNextKey] = useState(rows.length);
  const [error, setError] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  function updateRow(key: number, patch: Partial<MedicationRow>) {
    setRows((prev) => prev.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  function addRow() {
    setRows((prev) => [...prev, emptyRow(nextKey)]);
    setNextKey((k) => k + 1);
  }

  function removeRow(key: number) {
    setRows((prev) => prev.filter((row) => row.key !== key));
  }

  function handleSubmit() {
    setError(null);

    if (!animalId) {
      setError('Hayvan seçin.');
      return;
    }
    if (!eventTypeId) {
      setError('Olay tipi seçin.');
      return;
    }
    if (!eventDate) {
      setError('Tarih seçin.');
      return;
    }

    const meds: HealthEventMedicationInput[] = [];
    for (const row of rows) {
      if (!row.medicationId) continue; // bos satir - atla
      meds.push({
        medicationId: Number(row.medicationId),
        dosageAmount: row.dosageAmount ? Number(row.dosageAmount) : null,
        dosageUnitId: row.dosageUnitId ? Number(row.dosageUnitId) : null,
      });
    }

    startTransition(async () => {
      const result = eventId
        ? await updateHealthEventAction(
            eventId,
            animalId,
            Number(eventTypeId),
            eventDate,
            diseaseId ? Number(diseaseId) : null,
            meds,
            veterinarianNote.trim() || null,
            cost ? Number(cost) : null,
            note.trim() || null
          )
        : await createHealthEventAction(
            animalId,
            Number(eventTypeId),
            eventDate,
            diseaseId ? Number(diseaseId) : null,
            meds,
            veterinarianNote.trim() || null,
            cost ? Number(cost) : null,
            note.trim() || null
          );
      if (result.error !== undefined) {
        setError(result.error);
        return;
      }
      router.push('/health-events');
    });
  }

  const fieldClass =
    'min-h-[44px] w-full rounded border border-slate-300 px-3 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:py-1.5 sm:text-sm';

  return (
    <div className="max-w-2xl space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Hayvan <span className="text-red-500">*</span>
          </label>
          <SearchableSelect
            options={animals.map((a) => ({ value: a.id, label: a.label }))}
            value={animalId}
            onChange={setAnimalId}
            required
            placeholder="Hayvan seçiniz..."
            searchPlaceholder="Küpe son 4 hane veya isim..."
          />
        </div>
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Olay Tipi <span className="text-red-500">*</span>
          </label>
          <select value={eventTypeId} onChange={(e) => setEventTypeId(e.target.value)} className={fieldClass}>
            <option value="" disabled>
              Seçiniz...
            </option>
            {eventTypes.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">
            Tarih <span className="text-red-500">*</span>
          </label>
          <input type="date" value={eventDate} onChange={(e) => setEventDate(e.target.value)} className={fieldClass} />
        </div>
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">Hastalık/Tanı</label>
          <select value={diseaseId} onChange={(e) => setDiseaseId(e.target.value)} className={fieldClass}>
            <option value="">Yok</option>
            {diseases.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-700">Veteriner Notu</label>
        <textarea value={veterinarianNote} onChange={(e) => setVeterinarianNote(e.target.value)} rows={2} className={fieldClass} />
      </div>

      <div>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-1">
          <label className="block text-sm font-medium text-slate-700">İlaçlar</label>
          <span className="text-xs text-slate-400">Bir muayenede birden fazla ilaç kullanılabilir</span>
        </div>
        <div className="space-y-2.5">
          {rows.map((row) => (
            <div key={row.key} className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 sm:flex-row sm:items-center sm:bg-transparent sm:p-2">
              <select
                value={row.medicationId}
                onChange={(e) => updateRow(row.key, { medicationId: e.target.value })}
                className="min-h-[44px] w-full rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:flex-1 sm:px-2 sm:py-1.5 sm:text-sm"
              >
                <option value="">İlaç seçin...</option>
                {medications.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.01"
                  min="0"
                  placeholder="Doz"
                  value={row.dosageAmount}
                  onChange={(e) => updateRow(row.key, { dosageAmount: e.target.value })}
                  className="min-h-[44px] flex-1 rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:w-24 sm:flex-none sm:px-2 sm:py-1.5 sm:text-sm"
                />
                <select
                  value={row.dosageUnitId}
                  onChange={(e) => updateRow(row.key, { dosageUnitId: e.target.value })}
                  className="min-h-[44px] flex-1 rounded border border-slate-300 bg-white px-2.5 py-2 text-base text-slate-900 focus:border-slate-500 focus:outline-none sm:min-h-0 sm:w-28 sm:flex-none sm:px-2 sm:py-1.5 sm:text-sm"
                >
                  <option value="">Birim</option>
                  {dosageUnits.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => removeRow(row.key)}
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded border border-slate-200 bg-white text-sm text-slate-500 hover:bg-slate-100 hover:text-red-600 sm:h-auto sm:w-auto sm:border-0 sm:bg-transparent sm:px-2 sm:py-1.5"
                  aria-label="İlacı kaldır"
                >
                  ✕
                </button>
              </div>
            </div>
          ))}
        </div>
        <button
          type="button"
          onClick={addRow}
          className="mt-2 min-h-[44px] w-full rounded border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 sm:min-h-0 sm:w-auto sm:py-1.5"
        >
          + İlaç Ekle
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">Maliyet (TL)</label>
          <input
            type="number"
            inputMode="decimal"
            step="0.01"
            min="0"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            className={fieldClass}
          />
        </div>
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">Not</label>
          <input type="text" value={note} onChange={(e) => setNote(e.target.value)} className={fieldClass} />
        </div>
      </div>

      {error && <div className="rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>}

      <div className="sticky bottom-16 z-10 -mx-4 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:static sm:mx-0 sm:border-t-0 sm:bg-transparent sm:p-0">
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isPending}
          className="min-h-[44px] w-full rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-emerald-700 disabled:opacity-50 sm:min-h-0 sm:w-auto"
        >
          {isPending ? 'Kaydediliyor...' : eventId ? 'Değişiklikleri Kaydet' : 'Sağlık Olayını Kaydet'}
        </button>
      </div>
    </div>
  );
}
