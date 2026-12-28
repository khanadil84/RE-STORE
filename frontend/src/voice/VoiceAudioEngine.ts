const TARGET_SAMPLE_RATE = 16000
const FRAME_SAMPLES = 3200
const MAX_PENDING_SAMPLES = FRAME_SAMPLES * 4
const PLAYBACK_SCHEDULE_AHEAD_S = 0.03
const PLAYBACK_EPSILON_S = 0.01

const WORKLET_SOURCE = `
class RestoreCaptureProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0]
    if (input && input.length > 0 && input[0] && input[0].length > 0) {
      this.port.postMessage(new Float32Array(input[0]))
    }
    return true
  }
}
registerProcessor('restore-capture-processor', RestoreCaptureProcessor)
`

export interface VoiceEngineCallbacks {
  onPlaybackStart?: (() => void) | null
  onPlaybackEnd?: (() => void) | null
  onPlaybackError?: ((message: string) => void) | null
  onCaptureError?: ((message: string) => void) | null
}

function bytesFromBase64(b64: string): Uint8Array {
  const binary = atob(b64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  return bytes
}

export class VoiceAudioEngine {
  onPlaybackStart: (() => void) | null = null
  onPlaybackEnd: (() => void) | null = null
  onPlaybackError: ((message: string) => void) | null = null
  onCaptureError: ((message: string) => void) | null = null

  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private sourceNode: MediaStreamAudioSourceNode | null = null
  private workletNode: AudioWorkletNode | null = null
  private scriptNode: ScriptProcessorNode | null = null
  private muteGain: GainNode | null = null
  private playbackGain: GainNode | null = null

  private onFrame: ((frame: ArrayBuffer) => void) | null = null
  private captureEnabled = true
  private floatQueue: Float32Array = new Float32Array(0)
  private readPosition = 0
  private int16Pending: number[] = []

  private rawParts: Uint8Array[] = []
  private rawLength = 0
  private streamOpen = false
  private decoding = false
  private decodeAgain = false
  private scheduledDuration = 0
  private nextStartAt = 0
  private everDecoded = false
  private playing = false
  private expectingAudio = false
  private sources = new Set<AudioBufferSourceNode>()
  private disposed = false

  get isPlaying(): boolean {
    return this.playing
  }

  get hasPendingAudio(): boolean {
    return this.expectingAudio || this.rawLength > 0 || this.decoding || this.sources.size > 0
  }

  async startCapture(onFrame: (frame: ArrayBuffer) => void): Promise<void> {
    if (this.disposed) throw new Error('Engine disposed')
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      throw new DOMException('Microphone capture is unavailable in this browser.', 'NotSupportedError')
    }

    this.onFrame = onFrame

    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
    } catch (err) {
      const name = err instanceof DOMException ? err.name : 'NotSupportedError'
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        throw new DOMException('Microphone permission was denied.', 'NotAllowedError')
      }
      if (name === 'NotFoundError' || name === 'OverconstrainedError') {
        throw new DOMException('No microphone was found on this device.', 'NotFoundError')
      }
      throw err
    }

    this.stream = stream
    const track = stream.getAudioTracks()[0]
    if (track) {
      track.onended = () => {
        if (!this.disposed) {
          this.onCaptureError?.('Microphone device disconnected.')
        }
      }
    }

    const ContextCtor: typeof AudioContext =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext!
    const context = new ContextCtor({ sampleRate: TARGET_SAMPLE_RATE })
    this.context = context

    if (context.state === 'suspended') {
      try {
        await context.resume()
      } catch {
        // Capture still works while suspended in most browsers; playback resume is handled separately.
      }
    }

    const source = context.createMediaStreamSource(stream)
    this.sourceNode = source
    const mute = context.createGain()
    mute.gain.value = 0
    this.muteGain = mute

    let attached = false
    try {
      const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: 'text/javascript' }))
      try {
        await context.audioWorklet.addModule(url)
      } finally {
        URL.revokeObjectURL(url)
      }
      const node = new AudioWorkletNode(context, 'restore-capture-processor')
      node.port.onmessage = (event: MessageEvent) => {
        if (event.data instanceof Float32Array) this.pushBlock(event.data)
      }
      source.connect(node)
      node.connect(mute)
      mute.connect(context.destination)
      this.workletNode = node
      attached = true
    } catch {
      attached = false
    }

    if (!attached) {
      const processor = context.createScriptProcessor(4096, 1, 1)
      processor.onaudioprocess = (event: AudioProcessingEvent) => {
        this.pushBlock(new Float32Array(event.inputBuffer.getChannelData(0)))
      }
      source.connect(processor)
      processor.connect(mute)
      mute.connect(context.destination)
      this.scriptNode = processor
    }
  }

  setCaptureEnabled(enabled: boolean): void {
    this.captureEnabled = enabled
    const track = this.stream?.getAudioTracks()[0]
    if (track) track.enabled = enabled
  }

  beginAudioStream(): void {
    this.rawParts = []
    this.rawLength = 0
    this.streamOpen = false
    this.scheduledDuration = 0
    this.nextStartAt = this.context ? this.context.currentTime : 0
    this.everDecoded = false
    this.expectingAudio = true
  }

  enqueueAudio(base64: string): void {
    if (this.disposed || !this.context) return
    let bytes: Uint8Array
    try {
      bytes = bytesFromBase64(base64)
    } catch {
      return
    }
    if (bytes.length === 0) return
    this.rawParts.push(bytes)
    this.rawLength += bytes.length
    this.streamOpen = true
    void this.pumpDecode(false)
  }

  finishAudio(): void {
    if (this.disposed) return
    this.streamOpen = false
    void this.pumpDecode(true)
  }

  interruptPlayback(): void {
    for (const source of Array.from(this.sources)) {
      try {
        source.onended = null
        source.stop()
      } catch {
        // already stopped
      }
      this.sources.delete(source)
    }
    this.rawParts = []
    this.rawLength = 0
    this.streamOpen = false
    this.scheduledDuration = 0
    this.nextStartAt = this.context ? this.context.currentTime : 0
    const shouldNotify = this.playing || this.expectingAudio
    this.playing = false
    this.expectingAudio = false
    if (shouldNotify) this.onPlaybackEnd?.()
  }

  async dispose(): Promise<void> {
    if (this.disposed) return
    this.disposed = true
    this.onFrame = null

    this.interruptPlayback()

    if (this.workletNode) {
      try {
        this.workletNode.port.onmessage = null
        this.workletNode.disconnect()
      } catch {
        // ignore
      }
      this.workletNode = null
    }
    if (this.scriptNode) {
      try {
        this.scriptNode.onaudioprocess = null
        this.scriptNode.disconnect()
      } catch {
        // ignore
      }
      this.scriptNode = null
    }
    if (this.muteGain) {
      try {
        this.muteGain.disconnect()
      } catch {
        // ignore
      }
      this.muteGain = null
    }
    if (this.playbackGain) {
      try {
        this.playbackGain.disconnect()
      } catch {
        // ignore
      }
      this.playbackGain = null
    }
    if (this.sourceNode) {
      try {
        this.sourceNode.disconnect()
      } catch {
        // ignore
      }
      this.sourceNode = null
    }

    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.onended = null
        track.stop()
      }
      this.stream = null
    }

    if (this.context) {
      const context = this.context
      this.context = null
      try {
        await context.close()
      } catch {
        // ignore
      }
    }
  }

  private pushBlock(block: Float32Array): void {
    if (this.disposed || !this.captureEnabled) return

    const merged = new Float32Array(this.floatQueue.length + block.length)
    merged.set(this.floatQueue, 0)
    merged.set(block, this.floatQueue.length)
    this.floatQueue = merged

    const contextRate = this.context?.sampleRate ?? TARGET_SAMPLE_RATE
    const step = contextRate / TARGET_SAMPLE_RATE

    while (this.readPosition + 1 < this.floatQueue.length) {
      const index = Math.floor(this.readPosition)
      const fraction = this.readPosition - index
      const sample =
        this.floatQueue[index] * (1 - fraction) + this.floatQueue[index + 1] * fraction
      const clamped = sample < -1 ? -1 : sample > 1 ? 1 : sample
      this.int16Pending.push(clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff)
      this.readPosition += step
    }

    const consumed = Math.floor(this.readPosition)
    if (consumed > 0) {
      this.floatQueue = this.floatQueue.slice(consumed)
      this.readPosition -= consumed
    }

    if (this.int16Pending.length > MAX_PENDING_SAMPLES) {
      this.int16Pending = this.int16Pending.slice(
        this.int16Pending.length - MAX_PENDING_SAMPLES,
      )
    }

    while (this.int16Pending.length >= FRAME_SAMPLES) {
      const frame = new Int16Array(FRAME_SAMPLES)
      for (let i = 0; i < FRAME_SAMPLES; i += 1) {
        frame[i] = this.int16Pending[i]
      }
      this.int16Pending = this.int16Pending.slice(FRAME_SAMPLES)
      this.onFrame?.(frame.buffer)
    }
  }

  private async pumpDecode(final: boolean): Promise<void> {
    if (this.disposed || !this.context) return
    if (this.decoding) {
      this.decodeAgain = true
      return
    }
    this.decoding = true
    try {
      do {
        this.decodeAgain = false
        if (this.rawLength === 0) break

        const combined = new Uint8Array(this.rawLength)
        let offset = 0
        for (const part of this.rawParts) {
          combined.set(part, offset)
          offset += part.length
        }

        let decoded: AudioBuffer
        try {
          decoded = await this.context.decodeAudioData(combined.buffer.slice(0))
        } catch {
          if (final && !this.everDecoded && this.rawLength > 0) {
            this.onPlaybackError?.('Received audio could not be decoded.')
          }
          break
        }

        this.everDecoded = true

        if (decoded.duration > this.scheduledDuration + PLAYBACK_EPSILON_S) {
          const sampleOffset = Math.floor(this.scheduledDuration * decoded.sampleRate)
          if (decoded.length > sampleOffset) {
            const tail = this.context.createBuffer(
              decoded.numberOfChannels,
              decoded.length - sampleOffset,
              decoded.sampleRate,
            )
            for (let channel = 0; channel < decoded.numberOfChannels; channel += 1) {
              tail
                .getChannelData(channel)
                .set(decoded.getChannelData(channel).subarray(sampleOffset))
            }

            if (this.context.state === 'suspended') {
              try {
                await this.context.resume()
              } catch {
                this.onPlaybackError?.('Browser blocked audio playback (autoplay policy).')
              }
            }

            const source = this.context.createBufferSource()
            source.buffer = tail
            if (!this.playbackGain) {
              this.playbackGain = this.context.createGain()
              this.playbackGain.gain.value = 1
              this.playbackGain.connect(this.context.destination)
            }
            source.connect(this.playbackGain)

            const startAt = Math.max(
              this.context.currentTime + PLAYBACK_SCHEDULE_AHEAD_S,
              this.nextStartAt,
            )
            source.start(startAt)
            this.nextStartAt = startAt + tail.duration
            this.sources.add(source)
            source.onended = () => {
              this.sources.delete(source)
              this.maybeFinishPlayback()
            }

            this.scheduledDuration = decoded.duration
            if (!this.playing) {
              this.playing = true
              this.onPlaybackStart?.()
            }
          }
        }
      } while (this.decodeAgain)
    } finally {
      this.decoding = false
    }
    this.maybeFinishPlayback()
  }

  private maybeFinishPlayback(): void {
    if (this.disposed) return
    if (
      this.expectingAudio &&
      !this.streamOpen &&
      !this.decoding &&
      this.sources.size === 0
    ) {
      this.expectingAudio = false
      this.playing = false
      this.rawParts = []
      this.rawLength = 0
      this.onPlaybackEnd?.()
    }
  }
}
