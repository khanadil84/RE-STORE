import React, { useState } from 'react'
import { useRestore } from '../../context/RestoreContext'
import { Modal, Spinner } from '../ui/Primitives'

export function NewMissionModal() {
  const { newMissionModalOpen, setNewMissionModalOpen, createMission } = useRestore()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleClose = () => {
    if (submitting) return
    setError(null)
    setNewMissionModalOpen(false)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const cleanTitle = title.trim()
    const cleanDesc = description.trim()
    if (cleanTitle.length < 3) {
      setError('Mission title must be at least 3 characters.')
      return
    }
    if (cleanDesc.length < 5) {
      setError('Household situation description must be at least 5 characters.')
      return
    }
    setError(null)
    setSubmitting(true)
    const created = await createMission(cleanTitle, cleanDesc)
    setSubmitting(false)
    if (created) {
      setTitle('')
      setDescription('')
      setNewMissionModalOpen(false)
    }
  }

  return (
    <Modal
      open={newMissionModalOpen}
      onClose={handleClose}
      title="Initialize Recovery Mission"
      subtitle="Creates a persistent household recovery mission via POST /api/missions."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="mission-title"
            className="block text-[11px] font-mono-tech font-semibold uppercase tracking-[0.08em] text-[#B8B8B8] mb-1.5"
          >
            Mission Title
          </label>
          <input
            id="mission-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Flood document recovery — Ward 14 household"
            maxLength={150}
            className="w-full px-3.5 py-2.5 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-sm text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
            required
          />
          <div className="mt-1 text-[10px] font-mono-tech text-[#8D8E92] text-right">
            {title.length} / 150
          </div>
        </div>

        <div>
          <label
            htmlFor="mission-desc"
            className="block text-[11px] font-mono-tech font-semibold uppercase tracking-[0.08em] text-[#B8B8B8] mb-1.5"
          >
            Household Situation & Recovery Requirements
          </label>
          <textarea
            id="mission-desc"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe which essential records, property documents, education certificates, or financial papers were affected. Never enter passwords, OTPs, or banking PINs."
            rows={5}
            maxLength={5000}
            className="w-full px-3.5 py-2.5 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-sm text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none resize-y"
            required
          />
          <div className="mt-1 text-[10px] font-mono-tech text-[#8D8E92] flex justify-between">
            <span>Do not include passwords, OTPs, or PINs.</span>
            <span>{description.length} / 5000</span>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
            {error}
          </div>
        )}

        <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#45474B]">
          <button
            type="button"
            onClick={handleClose}
            className="px-4 py-2 text-xs font-medium text-[#B8B8B8] hover:text-[#F5F2ED] bg-[#303236] hover:bg-[#383A3F] border border-[#45474B] rounded-[4px] cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] disabled:opacity-60 text-[#202124] rounded-[4px] cursor-pointer"
          >
            {submitting ? <Spinner label="Creating..." /> : 'Create Mission'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
