import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, it } from 'vitest'
import { Dialog, SelectField } from '../components/ui'
import { renderApp } from './utils'

function Albums({ inDialog = false }: { inDialog?: boolean }) {
  const [value, setValue] = useState('')
  const content = (
    <form aria-label="Album form">
      <SelectField label="Album" name="album" value={value} onChange={(e) => setValue(e.target.value)}>
        <option value="">Unfiled</option>
        <option value="closed" disabled>
          Closed album
        </option>
        <option value="ceremony">Ceremony</option>
        <option value="reception">Reception</option>
      </SelectField>
      <p role="status">Selected: {value || 'none'}</p>
    </form>
  )
  return inDialog ? (
    <Dialog open onClose={() => {}} title="Move photos">
      {content}
    </Dialog>
  ) : (
    content
  )
}

it('uses a styled listbox and preserves real native form/change semantics', async () => {
  renderApp(<Albums />)
  const combo = screen.getByRole('combobox', { name: 'Album' })
  expect(combo).toHaveTextContent('Unfiled')
  await userEvent.click(combo)
  expect(screen.getByRole('listbox', { name: 'Album' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('option', { name: 'Reception' }))
  expect(combo).toHaveTextContent('Reception')
  expect(screen.getByText('Selected: reception')).toBeInTheDocument()
  expect(new FormData(screen.getByRole('form') as HTMLFormElement).get('album')).toBe('reception')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

it('supports arrows, Home/End, typeahead and Escape without committing a cancelled option', async () => {
  renderApp(<Albums />)
  const combo = screen.getByRole('combobox', { name: 'Album' })
  combo.focus()
  await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
  expect(combo).toHaveTextContent('Ceremony')
  await userEvent.click(combo)
  await userEvent.keyboard('{End}{Escape}')
  expect(combo).toHaveTextContent('Ceremony')
  await userEvent.keyboard('r{Enter}')
  expect(combo).toHaveTextContent('Reception')
  await userEvent.click(combo)
  await userEvent.keyboard('{Home}{Enter}')
  expect(combo).toHaveTextContent('Unfiled')
})

it('dismisses outside, keeps focus and does not close its parent dialog on Escape', async () => {
  renderApp(<Albums inDialog />)
  const combo = screen.getByRole('combobox', { name: 'Album' })
  await userEvent.click(combo)
  await userEvent.keyboard('{Escape}')
  expect(screen.getByRole('dialog')).toBeInTheDocument()
  expect(combo).toHaveFocus()
  await userEvent.click(combo)
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

it('does not choose disabled options or open a disabled control', async () => {
  const view = renderApp(<Albums />)
  await userEvent.click(screen.getByRole('combobox'))
  await userEvent.click(screen.getByRole('option', { name: 'Closed album' }))
  expect(screen.getByText('Selected: none')).toBeInTheDocument()
  view.unmount()
  renderApp(
    <SelectField label="Unavailable" disabled value="a">
      <option value="a">Album A</option>
    </SelectField>,
  )
  expect(screen.getByRole('combobox')).toBeDisabled()
})

it('closes when disabled externally and stays closed when re-enabled', async () => {
  const option = <option value="a">Album A</option>
  const view = render(<SelectField label="Album" value="a">{option}</SelectField>)
  await userEvent.click(screen.getByRole('combobox'))
  expect(screen.getByRole('listbox')).toBeInTheDocument()
  view.rerender(<SelectField label="Album" value="a" disabled>{option}</SelectField>)
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  view.rerender(<SelectField label="Album" value="a">{option}</SelectField>)
  expect(screen.getByRole('combobox')).toHaveAttribute('aria-expanded', 'false')
})
