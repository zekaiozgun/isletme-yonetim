'use client';

import { useState } from 'react';
import { ResourceForm, type ClientFieldConfig, type FormState } from './ResourceForm';

interface SelectOption {
  value: string;
  label: string;
}

/**
 * Gebelik Kontrolü formu için ResourceForm'un ince sarmalayıcısı.
 *
 * Hayvanın bu gebelikle ilgili geçerli bir tohumlama/aşım kaydı zaten varsa
 * (ister Aşım Kaydı seçilmiş olsun, ister doğrudan Anne seçilip hayvanın aktif
 * tohumlama kaydı bulunsun) Baba / Boğa giriş alanı açılmaz; yerine baba adı
 * salt-okunur bilgi kutusunda gösterilir. Geçerli bir tohumlama kaydı yoksa
 * opsiyonel Baba / Boğa alanı açılır.
 */
export function PregnancyCheckForm({
  fields,
  options,
  action,
  submitLabel,
  redirectTo,
  initialValues,
  bredSireByEventId,
  bredSireByDamId,
}: {
  fields: ClientFieldConfig[];
  options: Record<string, SelectOption[]>;
  action: (prevState: FormState, formData: FormData) => Promise<FormState>;
  submitLabel: string;
  redirectTo?: string;
  initialValues?: Record<string, unknown>;
  bredSireByEventId: Record<string, string>;
  bredSireByDamId: Record<string, string>;
}) {
  const [selectedBreedingEventId, setSelectedBreedingEventId] = useState<string>(
    initialValues?.breeding_event_id ? String(initialValues.breeding_event_id) : ''
  );
  const [selectedDamId, setSelectedDamId] = useState<string>(
    initialValues?.dam_id ? String(initialValues.dam_id) : ''
  );

  let hiddenFields: Record<string, string> | undefined;

  if (selectedBreedingEventId) {
    const autoSire = bredSireByEventId[selectedBreedingEventId];
    hiddenFields = {
      sire_id: autoSire
        ? `Baba (tohumlama kaydından otomatik): ${autoSire}`
        : 'Baba bilgisi seçilen aşım kaydından otomatik alınacaktır.',
    };
  } else if (selectedDamId) {
    const autoSire = bredSireByDamId[selectedDamId];
    if (autoSire) {
      hiddenFields = {
        sire_id: `Baba (önceki tohumlamadan otomatik): ${autoSire}`,
      };
    }
  } else if (!initialValues?.sire_id) {
    // Henuz ne asim kaydi ne de anne secilmisse, Baba / Boga alani kapali baslar.
    hiddenFields = { sire_id: '' };
  }

  function handleFieldChange(fieldName: string, value: string) {
    if (fieldName === 'breeding_event_id') {
      setSelectedBreedingEventId(value);
    } else if (fieldName === 'dam_id') {
      setSelectedDamId(value);
    }
  }

  return (
    <ResourceForm
      fields={fields}
      options={options}
      action={action}
      submitLabel={submitLabel}
      initialValues={initialValues}
      redirectTo={redirectTo}
      hiddenFields={hiddenFields}
      onFieldChange={handleFieldChange}
    />
  );
}
