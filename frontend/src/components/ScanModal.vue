<script setup>
import { ref } from 'vue'
import { useMediaStore } from '../stores/mediaStore'
import { t } from '../i18n'
import { X, FolderSearch, CheckCircle2, AlertCircle, Sparkles } from 'lucide-vue-next'
import NativeDialog from './NativeDialog.vue'

const mediaStore = useMediaStore()
const scanPath = ref('')
const scanning = ref(false)
const scanResult = ref(null)
const errorMsg = ref('')

const handleStartScan = async (pathToScan = null) => {
  const target = pathToScan || scanPath.value.trim()
  if (!target) return
  scanning.value = true
  errorMsg.value = ''
  scanResult.value = null
  try {
    const res = await mediaStore.scanFolder(target)
    scanResult.value = res
  } catch (err) {
    errorMsg.value = err.response?.data?.detail || err.message
  } finally {
    scanning.value = false
  }
}

const handleInputEnter = (e) => {
  if (e.isComposing || e.keyCode === 229) return
  handleStartScan()
}

const handleClose = () => {
  mediaStore.scanModalOpen = false
  scanResult.value = null
  errorMsg.value = ''
}
</script>

<template>
  <NativeDialog
    :open="mediaStore.scanModalOpen"
    variant="modal"
    @close="handleClose"
  >
    <div
      class="border rounded-2xl max-w-lg w-full p-6 shadow-2xl relative select-none"
      style="background-color: var(--bg-surface); border-color: var(--border-hover); color: var(--text-primary);"
    >
      <button
        type="button"
        @click="handleClose"
        v-tooltip="t('common.close')"
        :aria-label="t('common.close')"
        class="absolute top-4 right-4 p-1 rounded-lg transition-colors cursor-pointer"
        style="color: var(--text-muted);"
      >
        <X class="w-5 h-5" />
      </button>

      <div class="flex items-center gap-3 mb-4">
        <div
          class="w-10 h-10 rounded-xl border flex items-center justify-center shrink-0"
          style="background-color: var(--accent-light); border-color: var(--accent-border); color: var(--accent-text);"
        >
          <FolderSearch class="w-5 h-5" />
        </div>
        <div>
          <h3 class="text-base font-semibold" style="color: var(--text-primary);">{{ t('scan.title') }}</h3>
          <p class="text-xs" style="color: var(--text-secondary);">{{ t('scan.subtitle') }}</p>
        </div>
      </div>

      <!-- Path Input Form -->
      <div class="space-y-4">
        <div>
          <label class="block text-xs font-medium mb-1.5" style="color: var(--text-secondary);">
            {{ t('scan.inputLabel') }}
          </label>
          <div class="flex items-center gap-2">
            <input
              v-model="scanPath"
              type="text"
              :placeholder="t('scan.placeholder')"
              class="flex-grow border rounded-xl px-3.5 py-2 text-xs focus:outline-none"
              style="background-color: var(--bg-surface-elevated); border-color: var(--border-color); color: var(--text-primary);"
              @keydown.enter="handleInputEnter"
            />
            <button
              type="button"
              @click="() => handleStartScan()"
              :disabled="scanning || !scanPath.trim()"
              class="disabled:opacity-40 text-white text-xs font-medium px-4 py-2 rounded-xl transition-all shadow-md shrink-0 cursor-pointer"
              style="background-color: var(--accent-color);"
            >
              <span v-if="scanning">{{ t('scan.scanningBtn') }}</span>
              <span v-else>{{ t('scan.startBtn') }}</span>
            </button>
          </div>
        </div>

        <!-- Quick Demo Presets -->
        <div
          class="rounded-xl p-3 border"
          style="background-color: var(--bg-surface-elevated); border-color: var(--border-color);"
        >
          <div class="text-[11px] font-medium mb-2 flex items-center gap-1.5" style="color: var(--text-secondary);">
            <Sparkles class="w-3.5 h-3.5" style="color: var(--accent-text);" />
            <span>{{ t('scan.quickSampleTitle') }}</span>
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              @click="handleStartScan('sample_media')"
              class="text-xs border px-3 py-1.5 rounded-lg transition-colors cursor-pointer"
              style="background-color: var(--accent-light); border-color: var(--accent-border); color: var(--accent-text);"
            >
              {{ t('scan.sampleBtn') }}
            </button>
          </div>
        </div>

        <!-- Success Result -->
        <div
          v-if="scanResult"
          class="bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-3 flex items-start gap-2.5 text-emerald-600 dark:text-emerald-300 text-xs"
        >
          <CheckCircle2 class="w-4 h-4 shrink-0 mt-0.5 text-emerald-500" />
          <div>
            <div class="font-semibold">{{ t('scan.successTitle') }}</div>
            <div class="text-[11px] opacity-85 mt-0.5">
              {{ t('scan.successDesc', { files: scanResult.total_files, units: scanResult.total_units }) }}
            </div>
          </div>
        </div>

        <!-- Error Msg -->
        <div
          v-if="errorMsg"
          class="bg-rose-500/10 border border-rose-500/30 rounded-xl p-3 flex items-start gap-2.5 text-rose-600 dark:text-rose-300 text-xs"
        >
          <AlertCircle class="w-4 h-4 shrink-0 mt-0.5 text-rose-500" />
          <div>{{ errorMsg }}</div>
        </div>
      </div>
    </div>
  </NativeDialog>
</template>
