import { useState } from 'react'

export default function AddressButton({ address }: { address: string }) {
  const [label, setLabel] = useState('Copy')

  async function copy() {
    try {
      await navigator.clipboard.writeText(address)
      setLabel('Copied')
    } catch {
      setLabel("Couldn't copy")
    }
    setTimeout(() => setLabel('Copy'), 1500)
  }

  return (
    <button className="address" onClick={copy} title="Copy address">
      <code>{address}</code>
      <span>{label}</span>
    </button>
  )
}
