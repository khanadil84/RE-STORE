import React, { useMemo, useRef, useState } from 'react'
import {
  Cpu,
  FileImage,
  FileText,
  FolderLock,
  Hash,
  Search,
  Upload,
} from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import {
  formatBytes,
  formatShortDate,
  formatStatusLabel,
  truncateHash,
} from '../lib/format'
import {
  EmptyState,
  Panel,
  SafetyCallout,
  SectionHeader,
  StatusBadge,
} from '../components/ui/Primitives'

const ACCEPTED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png']
const ACCEPTED_MIMES = ['application/pdf', 'image/jpeg', 'image/png']
const MAX_BYTES = 10 * 1024 * 1024

export function EvidenceVaultView() {
  const {
    activeMission,
    evidence,
    uploadEvidence,
    openEvidenceInDocAI,
    setNewMissionModalOpen,
    docJobs,
  } = useRestore()

  const fileInputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number>(0)
  const [uploadingFileName, setUploadingFileName] = useState<string>('')
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState<'all' | 'pdf' | 'image'>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | 'unverified' | 'verified'>('all')

  const validateAndUpload = async (file: File) => {
    if (!activeMission) return
    setUploadError(null)
    const lowerName = file.name.toLowerCase()
    const hasValidExt = ACCEPTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
    const hasValidMime = ACCEPTED_MIMES.includes(file.type)

    if (!hasValidExt || !hasValidMime) {
      setUploadError('Only PDF, JPG, JPEG, and PNG files with matching MIME type are accepted.')
      return
    }
    if (file.size === 0) {
      setUploadError('Selected file is empty.')
      return
    }
    if (file.size > MAX_BYTES) {
      setUploadError(`File exceeds maximum allowed size of 10 MB (${formatBytes(file.size)}).`)
      return
    }

    setUploading(true)
    setUploadingFileName(file.name)
    setUploadProgress(0)
    const uploaded = await uploadEvidence(activeMission.id, file, (pct) => setUploadProgress(pct))
    setUploading(false)
    if (uploaded) {
      setUploadProgress(100)
      window.setTimeout(() => {
        setUploadProgress(0)
        setUploadingFileName('')
      }, 1200)
    } else {
      setUploadProgress(0)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files?.[0]
    if (file) void validateAndUpload(file)
  }

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) void validateAndUpload(file)
    e.target.value = ''
  }

  const filteredEvidence = useMemo(() => {
    const q = search.trim().toLowerCase()
    return evidence.filter((item) => {
      if (q && !item.original_filename.toLowerCase().includes(q) && !item.sha256.toLowerCase().includes(q)) {
        return false
      }
      if (typeFilter === 'pdf' && item.content_type !== 'application/pdf') return false
      if (typeFilter === 'image' && !item.content_type.startsWith('image/')) return false
      if (statusFilter !== 'all' && item.verification_status.toLowerCase() !== statusFilter) {
        return false
      }
      return true
    })
  }, [evidence, search, typeFilter, statusFilter])

  const totalStoredBytes = evidence.reduce((sum, item) => sum + (item.file_size || 0), 0)

  if (!activeMission) {
    return (
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Secure Evidence Intake"
          title="Evidence Vault"
          description="Upload and organize household documents privately. Uploaded files remain UNVERIFIED until human review and are never processed by AI without explicit consent."
        />
        <EmptyState
          icon={FolderLock}
          title="No active mission selected"
          description="Select or create a recovery mission before uploading household evidence documents."
          action={
            <button
              type="button"
              onClick={() => setNewMissionModalOpen(true)}
              className="px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer"
            >
              Create Mission
            </button>
          }
        />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="Secure Evidence Intake · Mission Vault"
        title="Evidence Vault"
        description={`Private document storage for "${activeMission.title}". Supports PDF, JPG, JPEG, and PNG files up to 10 MB via POST /api/missions/{mission_id}/evidence.`}
        actions={
          <div className="flex items-center gap-3 text-xs font-mono-tech text-[#B8B8B8] bg-[#26282B] border border-[#45474B] px-3 py-2 rounded-[4px]">
            <span>{evidence.length} FILES</span>
            <span className="text-[#45474B]">|</span>
            <span>{formatBytes(totalStoredBytes)}</span>
          </div>
        }
      />

      <SafetyCallout title="Verification & Privacy Policy" tone="warning">
        Uploading a file stores it privately with a SHA-256 fingerprint and assigns status{' '}
        <span className="font-mono-tech font-semibold text-[#F5B942]">UNVERIFIED</span>. RE:STORE never
        auto-verifies documents and never submits them to Sarvam Document AI without your explicit consent.
      </SafetyCallout>

      {/* Drag and drop upload zone */}
      <Panel className="p-5">
        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          onClick={() => !uploading && fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if ((e.key === 'Enter' || e.key === ' ') && !uploading) {
              fileInputRef.current?.click()
            }
          }}
          className={`flex flex-col items-center justify-center text-center py-10 px-6 rounded-[4px] border-2 border-dashed transition-colors cursor-pointer ${
            dragging
              ? 'bg-[#FF8A32]/10 border-[#FF8A32]'
              : 'bg-[#26282B] border-[#45474B] hover:border-[#FF8A32]/70 hover:bg-[#2C2E32]'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
            onChange={handleInputChange}
            className="hidden"
          />
          <div className="w-12 h-12 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center mb-3">
            <Upload className={`w-5 h-5 ${dragging ? 'text-[#FF8A32]' : 'text-[#F5F2ED]'}`} />
          </div>
          <p className="font-display text-base font-semibold text-[#F5F2ED]">
            {dragging ? 'Release file to upload evidence' : 'Drop evidence file here, or click to browse'}
          </p>
          <p className="mt-1.5 text-xs text-[#B8B8B8]">
            Accepted formats: <span className="font-mono-tech text-[#F5F2ED]">PDF, JPG, JPEG, PNG</span> · Maximum size:{' '}
            <span className="font-mono-tech text-[#F5F2ED]">10 MB</span>
          </p>
        </div>

        {(uploading || uploadProgress > 0) && (
          <div className="mt-4 p-3.5 bg-[#202124] border border-[#45474B] rounded-[4px]">
            <div className="flex items-center justify-between text-xs mb-2">
              <span className="font-medium text-[#F5F2ED] truncate">
                Uploading {uploadingFileName}
              </span>
              <span className="font-mono-tech text-[#FF8A32] tabular-nums">{uploadProgress}%</span>
            </div>
            <div className="h-2 w-full bg-[#383A3F] rounded-[2px] overflow-hidden">
              <div
                className="h-full bg-[#FF8A32] transition-[width] duration-150"
                style={{ width: `${uploadProgress}%` }}
              />
            </div>
          </div>
        )}

        {uploadError && (
          <div className="mt-3 px-3.5 py-2.5 bg-[#EF6461]/10 border border-[#EF6461]/40 rounded-[4px] text-xs text-[#EF6461]">
            {uploadError}
          </div>
        )}
      </Panel>

      {/* Search & filter controls */}
      <Panel className="overflow-hidden">
        <div className="p-4 bg-[#26282B] border-b border-[#45474B] flex flex-col md:flex-row gap-3 md:items-center md:justify-between">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-[#8D8E92] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search filename or SHA-256 fingerprint…"
              className="w-full pl-9 pr-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as 'all' | 'pdf' | 'image')}
              className="px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs font-mono-tech text-[#F5F2ED] outline-none cursor-pointer"
              aria-label="Filter by file type"
            >
              <option value="all">ALL TYPES</option>
              <option value="pdf">PDF ONLY</option>
              <option value="image">IMAGES (JPG/PNG)</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'unverified' | 'verified')}
              className="px-3 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs font-mono-tech text-[#F5F2ED] outline-none cursor-pointer"
              aria-label="Filter by verification status"
            >
              <option value="all">ALL STATUSES</option>
              <option value="unverified">UNVERIFIED</option>
              <option value="verified">VERIFIED</option>
            </select>
          </div>
        </div>

        {evidence.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={FolderLock}
              title="Evidence vault is empty"
              description="No documents have been uploaded for this mission yet. Upload PDF, JPG, JPEG, or PNG records above."
            />
          </div>
        ) : filteredEvidence.length === 0 ? (
          <div className="p-10 text-center text-xs text-[#B8B8B8]">
            No evidence files match your current search and filter criteria.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[#26282B] border-b border-[#45474B] text-[10px] font-mono-tech uppercase tracking-[0.1em] text-[#8D8E92]">
                  <th className="py-3 px-4 font-semibold">Document</th>
                  <th className="py-3 px-4 font-semibold">Type &amp; Size</th>
                  <th className="py-3 px-4 font-semibold">SHA-256 Digest</th>
                  <th className="py-3 px-4 font-semibold">Verification</th>
                  <th className="py-3 px-4 font-semibold">Uploaded</th>
                  <th className="py-3 px-4 font-semibold text-right">Doc AI Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#45474B]/70 text-xs">
                {filteredEvidence.map((item) => {
                  const isPdf = item.content_type === 'application/pdf'
                  const job = docJobs[item.id]
                  return (
                    <tr key={item.id} className="hover:bg-[#383A3F]/45 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-3 min-w-[200px]">
                          <div className="w-8 h-8 rounded-[4px] bg-[#202124] border border-[#45474B] flex items-center justify-center shrink-0">
                            {isPdf ? (
                              <FileText className="w-4 h-4 text-[#FF8A32]" />
                            ) : (
                              <FileImage className="w-4 h-4 text-[#F5B942]" />
                            )}
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-[#F5F2ED] truncate max-w-[260px]">
                              {item.original_filename}
                            </div>
                            <div className="text-[10px] font-mono-tech text-[#8D8E92]">
                              ID {item.id.slice(0, 8)}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="py-3.5 px-4 font-mono-tech text-[#B8B8B8] whitespace-nowrap">
                        <div className="text-[#F5F2ED]">{formatBytes(item.file_size)}</div>
                        <div className="text-[10px] text-[#8D8E92]">{item.content_type}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono-tech text-[11px] text-[#B8B8B8] whitespace-nowrap">
                        <span className="inline-flex items-center gap-1.5" title={item.sha256}>
                          <Hash className="w-3 h-3 text-[#8D8E92]" />
                          {truncateHash(item.sha256, 6)}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 whitespace-nowrap">
                        <StatusBadge
                          label={formatStatusLabel(item.verification_status)}
                          tone={item.verification_status === 'verified' ? 'success' : 'warning'}
                          dot
                        />
                      </td>
                      <td className="py-3.5 px-4 font-mono-tech text-[11px] text-[#B8B8B8] whitespace-nowrap">
                        {formatShortDate(item.created_at)}
                      </td>
                      <td className="py-3.5 px-4 text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => openEvidenceInDocAI(item.id)}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-[#202124] hover:bg-[#FF8A32] hover:text-[#202124] border border-[#45474B] hover:border-[#FF8A32] text-[#F5F2ED] text-[11px] font-mono-tech font-medium rounded-[4px] transition-colors cursor-pointer"
                        >
                          <Cpu className="w-3.5 h-3.5" />
                          {job ? formatStatusLabel(job.status) : 'Analyze'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  )
}
