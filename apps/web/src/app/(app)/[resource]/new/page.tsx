import Link from 'next/link';
import { notFound } from 'next/navigation';
import { apiGet, apiGetSafe, type ApiRecord } from '@/lib/api';
import { createResource } from '@/lib/actions';
import { loadFormOptions } from '@/lib/formOptions';
import { getResource, getRelatedLookups } from '@/lib/resources';
import { ResourceForm } from '@/components/ResourceForm';
import { HealthEventForm } from '@/components/HealthEventForm';
import { BreedingEventForm } from '@/components/BreedingEventForm';
import { PregnancyCheckForm } from '@/components/PregnancyCheckForm';
import { RelatedLookupsBar } from '@/components/RelatedLookupsBar';

interface MeResponse {
  role: 'YONETICI' | 'CALISAN';
}

export default async function NewResourcePage({
  params,
  searchParams,
}: {
  params: Promise<{ resource: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { resource: slug } = await params;
  const sp = await searchParams;
  const resource = getResource(slug);
  if (!resource) notFound();

  const prefillAnimalId = typeof sp.animal_id === 'string' ? sp.animal_id : undefined;
  const prefillDamId = typeof sp.dam_id === 'string' ? sp.dam_id : undefined;
  const prefillMotherId = typeof sp.mother_id === 'string' ? sp.mother_id : undefined;
  const initialValues: Record<string, unknown> = {};
  if (prefillAnimalId) initialValues.animal_id = prefillAnimalId;
  if (prefillDamId) initialValues.dam_id = prefillDamId;
  if (prefillMotherId) initialValues.mother_id = prefillMotherId;
  if (slug === 'pregnancy-checks') {
    initialValues.check_date = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Istanbul' }).format(new Date());
  }
  const hasInitialValues = Object.keys(initialValues).length > 0;

  const { options, clientFields } = await loadFormOptions(resource);
  const action = createResource.bind(null, resource.slug);
  const relatedLookups = getRelatedLookups(resource);

  // Bir saglik olayinda birden fazla ilac kullanilabildigi icin (bkz.
  // kullanici geri bildirimi), health-events genel ResourceForm yerine
  // ozel bir form kullanir (bkz. components/HealthEventForm.tsx).
  if (slug === 'health-events') {
    const [animals, eventTypes, diseases, medications, dosageUnits] = await Promise.all([
      apiGetSafe<ApiRecord[]>('/animals', []),
      apiGetSafe<ApiRecord[]>('/health-events/event-types', []),
      apiGetSafe<ApiRecord[]>('/health-events/diseases', []),
      apiGetSafe<ApiRecord[]>('/health-events/medications', []),
      apiGetSafe<ApiRecord[]>('/health-events/dosage-units', []),
    ]);
    return (
      <div>
        <div className="mb-4 flex items-center gap-3">
          <Link href={`/${resource.slug}`} className="text-sm text-slate-500 hover:text-slate-800">
            ← {resource.title}
          </Link>
        </div>
        <h1 className="mb-4 text-xl font-semibold text-slate-900">Yeni {resource.singularTitle}</h1>
        <RelatedLookupsBar items={relatedLookups} />
        <HealthEventForm
          animals={animals.map((a) => ({ id: String(a.id), label: `${String(a.tag_number)}${a.name ? ' - ' + String(a.name) : ''}` }))}
          eventTypes={eventTypes.map((t) => ({ id: Number(t.id), name: String(t.name) }))}
          diseases={diseases.map((d) => ({ id: Number(d.id), name: String(d.name) }))}
          medications={medications.map((m) => ({ id: Number(m.id), name: String(m.name) }))}
          dosageUnits={dosageUnits.map((u) => ({ id: Number(u.id), name: String(u.name) }))}
          defaultAnimalId={prefillAnimalId}
        />
      </div>
    );
  }

  // Calisan modunda hayvan girisi cift onaylidir: once "Incele ve Onayla"
  // ile ozet gosterilir, kayit ancak ikinci onaydan sonra olusturulur ve
  // bu andan itibaren Calisan icin kilitlenir (bkz. app/modules/animal).
  const me = await apiGet<MeResponse>('/auth/me');
  const requireConfirmation = slug === 'animals' && me.role === 'CALISAN';

  // Bir asim (tohumlama) kaydi girilirken, secilen "Anne Adayi" o an
  // zaten "Gebe" olarak kayitliysa formu engellemeden bir uyari gosterir
  // - sistem sebebi (dusuk mu, yanlis giris mi) varsaymaz, sadece
  // celiskiyi gorunur kilar (bkz. reports.list_bred_animals).
  const feedExpenseCategoryIds =
    slug === 'general-expenses'
      ? (options['/expenses/categories'] ?? [])
          .filter((opt) => opt.label.toLocaleLowerCase('tr-TR').includes('yem'))
          .map((opt) => opt.value)
      : [];

  const warningField =
    slug === 'breeding-events'
      ? {
          fieldName: 'dam_id',
          matchValues: (await apiGetSafe<ApiRecord[]>('/reports/bred-animals', []))
            .filter((a) => a.check_status === 'Gebe')
            .map((a) => String(a.animal_id)),
          message: '⚠ Bu hayvan şu anda "Gebe" olarak kayıtlı! Yeniden tohumlamak istediğinize emin misiniz?',
        }
      : slug === 'general-expenses' && feedExpenseCategoryIds.length > 0
        ? {
            fieldName: 'category_id',
            matchValues: feedExpenseCategoryIds,
            message:
              '⚠ Stok ve rasyon takibi yapılan yem/katkı alımlarını (buzağı yemi, arpa ezme, premix vb.) "Yem Alımları" ekranından girmeniz önerilir. Aynı alımı iki yere girerseniz maliyet raporlarında mükerrer sayım oluşur.',
          }
        : undefined;

  const bredSireByEventId: Record<string, string> = {};
  const bredSireByDamId: Record<string, string> = {};
  if (slug === 'pregnancy-checks') {
    const bredAnimals = await apiGetSafe<ApiRecord[]>('/reports/bred-animals', []);
    for (const item of bredAnimals) {
      const sireLabel = item.sire_label ? String(item.sire_label) : '';
      if (!sireLabel) continue;
      if (item.breeding_event_id !== undefined && item.breeding_event_id !== null) {
        bredSireByEventId[String(item.breeding_event_id)] = sireLabel;
      }
      if (item.animal_id !== undefined && item.animal_id !== null) {
        bredSireByDamId[String(item.animal_id)] = sireLabel;
      }
    }
  }

  return (
    <div>
      <div className="mb-4 flex items-center gap-3">
        <Link href={`/${resource.slug}`} className="text-sm text-slate-500 hover:text-slate-800">
          ← {resource.title}
        </Link>
      </div>
      <h1 className="mb-4 text-xl font-semibold text-slate-900">Yeni {resource.singularTitle}</h1>
      <RelatedLookupsBar items={relatedLookups} />
      {requireConfirmation && (
        <p className="mb-4 max-w-xl rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Bu kayıt, onayladıktan sonra sizin tarafınızdan değiştirilemez veya silinemez. Bilgileri dikkatle girin.
        </p>
      )}
      {slug === 'breeding-events' ? (
        <BreedingEventForm
          fields={clientFields}
          options={options}
          action={action}
          submitLabel={`${resource.singularTitle} Ekle`}
          initialValues={hasInitialValues ? initialValues : undefined}
          warningField={warningField}
          redirectTo={`/${resource.slug}`}
        />
      ) : slug === 'pregnancy-checks' ? (
        <PregnancyCheckForm
          fields={clientFields}
          options={options}
          action={action}
          submitLabel={`${resource.singularTitle} Ekle`}
          initialValues={hasInitialValues ? initialValues : undefined}
          redirectTo={`/${resource.slug}`}
          bredSireByEventId={bredSireByEventId}
          bredSireByDamId={bredSireByDamId}
        />
      ) : (
        <ResourceForm
          fields={clientFields}
          options={options}
          action={action}
          submitLabel={`${resource.singularTitle} Ekle`}
          initialValues={hasInitialValues ? initialValues : undefined}
          requireConfirmation={requireConfirmation}
          warningField={warningField}
          redirectTo={`/${resource.slug}`}
        />
      )}
    </div>
  );
}
