import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { Equipment } from '../../api/crm'
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, EmptyState, Icon, PageHeader, PageSpinner, Pager, TextField, useClientPagination } from '../../components/ui'
import { day, useCrm, useCurrency } from '../../features/crm/bits'
import { formatMoney, parseMajor, toMajorText } from '../../features/crm/money'

const CATEGORIES = ['camera', 'lens', 'light', 'audio', 'drone', 'storage', 'support', 'other']
const STATUS_LABEL: Record<Equipment['status'], string> = { available: 'Available', in_repair: 'In repair', retired: 'Retired' }

function EquipmentDialog({ item, onClose }: { item?: Equipment; onClose: () => void }) {
  const { org, financeManage } = useCrm()
  const currency = useCurrency()
  const qc = useQueryClient()
  const [f, setF] = useState({
    name: item?.name ?? '',
    category: item?.category ?? 'camera',
    make_model: item?.make_model ?? '',
    serial: item?.serial ?? '',
    purchased_on: item?.purchased_on ?? '',
    cost: item?.cost_minor != null ? toMajorText(item.cost_minor, currency) : '',
    status: item?.status ?? 'available',
  })
  const cost = f.cost.trim() ? parseMajor(f.cost, currency) : null
  const bad = f.cost.trim() !== '' && cost === null
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), category: f.category, make_model: f.make_model.trim() || null, serial: f.serial.trim() || null, purchased_on: f.purchased_on || null, status: f.status, ...(financeManage ? { cost_minor: cost } : {}) }
      return item ? crmApi.updateEquipment(org, item.id, body) : crmApi.addEquipment(org, body)
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
    },
  })
  return (
    <Dialog open onClose={onClose} title={item ? 'Edit equipment' : 'Add equipment'}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.name.trim() && !bad) save.mutate()
        }}
      >
        <TextField label="Name" value={f.name} maxLength={120} required autoFocus onChange={(e) => setF({ ...f, name: e.target.value })} hint="For example “Canon R6 body 1”" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Kind</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c[0].toUpperCase() + c.slice(1)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Status</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value as Equipment['status'] })}>
              {(Object.keys(STATUS_LABEL) as Equipment['status'][]).map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </select>
          </label>
          <TextField label="Make and model" value={f.make_model} maxLength={120} onChange={(e) => setF({ ...f, make_model: e.target.value })} />
          <TextField label="Serial number" value={f.serial} maxLength={80} onChange={(e) => setF({ ...f, serial: e.target.value })} />
          <TextField label="Bought on" type="date" value={f.purchased_on} onChange={(e) => setF({ ...f, purchased_on: e.target.value })} />
          {financeManage && <TextField label={`Cost (${currency})`} inputMode="decimal" value={f.cost} onChange={(e) => setF({ ...f, cost: e.target.value })} error={bad ? 'Enter an amount' : null} />}
        </div>
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.name.trim() || bad}>
            {item ? 'Save' : 'Add equipment'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function Bookings({ item }: { item: Equipment }) {
  const { org } = useCrm()
  const q = useQuery({ queryKey: ['crm', org, 'equipment-bookings', item.id], queryFn: () => crmApi.equipmentBookings(org, item.id), enabled: !!org })
  if (!q.data?.length) return <span className="text-muted">Not reserved</span>
  return (
    <ul role="list" className="space-y-0.5">
      {q.data.slice(0, 3).map((b) => (
        <li key={b.id} className="text-sm">
          {b.job_name}: {day(b.date_from)}
          {b.date_to !== b.date_from ? ` to ${day(b.date_to)}` : ''}
        </li>
      ))}
    </ul>
  )
}

/** Cameras, lenses and other gear: what you own, its state, and which job has it on which dates (a clash is refused). */
export default function Assets() {
  const { org, canManage, financeView } = useCrm()
  const currency = useCurrency()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['crm', org, 'equipment'], queryFn: () => crmApi.equipment(org), enabled: !!org })
  const page = useClientPagination(list.data ?? [], 25)
  const [editing, setEditing] = useState<Equipment | 'new' | null>(null)
  const [removing, setRemoving] = useState<Equipment | null>(null)
  const remove = useMutation({
    mutationFn: (id: string) => crmApi.deleteEquipment(org, id),
    onSuccess: () => {
      setRemoving(null)
      void qc.invalidateQueries({ queryKey: ['crm', org] })
    },
  })
  return (
    <div className="space-y-5">
      <PageHeader
        title="Assets"
        subtitle="Cameras, lenses and other equipment, and which job has them."
        actions={
          canManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setEditing('new')}>
              Add equipment
            </Button>
          )
        }
      />
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data?.length === 0 && <EmptyState title="No equipment yet" action={canManage ? <Button onClick={() => setEditing('new')}>Add the first item</Button> : undefined}>Add your kit, then reserve it from a job so two shoots never need the same body.</EmptyState>}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Item</th>
                <th className="px-4 py-3 font-medium">Kind</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Reserved for</th>
                {financeView && <th className="px-4 py-3 text-right font-medium">Cost</th>}
                {canManage && <th className="px-4 py-3" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {page.items.map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium">{e.name}</p>
                    <p className="text-sm text-muted">{[e.make_model, e.serial && `S/N ${e.serial}`].filter(Boolean).join(' · ')}</p>
                  </td>
                  <td className="px-4 py-3">{e.category}</td>
                  <td className="px-4 py-3">
                    <Badge tone={e.status === 'available' ? 'good' : e.status === 'in_repair' ? 'warn' : 'neutral'}>{STATUS_LABEL[e.status]}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Bookings item={e} />
                  </td>
                  {financeView && <td className="px-4 py-3 text-right tabular-nums">{e.cost_minor != null ? formatMoney(e.cost_minor, currency) : '—'}</td>}
                  {canManage && (
                    <td className="px-4 py-3 text-right">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(e)}>
                        Edit
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRemoving(e)}>
                        Delete
                      </Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={page.offset} limit={page.limit} total={page.total} onPage={page.setOffset} />
        </Card>
      )}
      {editing && <EquipmentDialog item={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog open={!!removing} title="Delete this equipment?" confirmLabel="Delete" danger busy={remove.isPending} error={remove.error?.message} onConfirm={() => removing && remove.mutate(removing.id)} onClose={() => setRemoving(null)}>
        {removing?.name} and its reservations are removed. Jobs themselves are not touched.
      </ConfirmDialog>
    </div>
  )
}
