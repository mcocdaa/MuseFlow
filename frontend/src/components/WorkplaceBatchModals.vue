<script setup>
import {
  BookmarkPlus,
  ListPlus,
  Tag,
  Play,
  X,
} from 'lucide-vue-next'
import { t, tData, tFacet } from '../i18n'

defineProps({
  isBatchMode: { type: Boolean, required: true },
  selectedCount: { type: Number, required: true },
  isAllSelected: { type: Boolean, required: true },
  showBatchSupersetModal: { type: Boolean, required: true },
  showBatchTagModal: { type: Boolean, required: true },
  supersets: { type: Array, default: () => [] },
  batchNewSupersetName: { type: String, default: '' },
  batchCategoryTabs: { type: Array, default: () => [] },
  batchTagCategory: { type: String, default: 'creator' },
  batchTagSearchQuery: { type: String, default: '' },
  batchFilteredTags: { type: Array, default: () => [] },
  batchSelectedTagId: { type: [Number, String, null], default: null },
  batchIsPrimaryLanding: { type: Boolean, default: true },
})

const emit = defineEmits([
  'toggle-select-all',
  'open-batch-superset',
  'batch-add-queue',
  'open-batch-tag',
  'batch-play-slideshow',
  'cancel-batch',
  'update:showBatchSupersetModal',
  'update:showBatchTagModal',
  'update:batchNewSupersetName',
  'update:batchTagCategory',
  'update:batchTagSearchQuery',
  'update:batchSelectedTagId',
  'update:batchIsPrimaryLanding',
  'batch-add-to-superset',
  'batch-create-and-add-superset',
  'confirm-batch-tag',
])
</script>

<template>
  <!-- Bottom Floating Batch Dock in Workplace -->
  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="transform translate-y-8 opacity-0"
    enter-to-class="transform translate-y-0 opacity-100"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="transform translate-y-0 opacity-100"
    leave-to-class="transform translate-y-8 opacity-0"
  >
    <div
      v-if="isBatchMode && selectedCount > 0"
      class="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 bg-gray-950/90 backdrop-blur-xl border border-purple-500/40 rounded-2xl px-5 py-3 shadow-2xl flex items-center gap-3 sm:gap-4 max-w-[95vw] overflow-x-auto text-xs"
    >
      <div class="flex items-center gap-2 pr-3 border-r border-white/10 shrink-0">
        <span class="font-semibold text-white">{{ t('batch.selectedCount', { count: selectedCount }) }}</span>
        <button
          @click="emit('toggle-select-all')"
          class="px-2 py-1 rounded-lg bg-white/10 hover:bg-white/15 text-gray-200 hover:text-white transition-colors text-[11px]"
        >
          {{ isAllSelected ? t('batch.deselectAll') : t('batch.selectAll') }}
        </button>
      </div>

      <div class="flex items-center gap-2 shrink-0">
        <button
          @click="emit('open-batch-superset')"
          class="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-pink-600 hover:bg-pink-500 text-white font-medium shadow-md shadow-pink-600/30 transition-all active:scale-95"
          :title="t('batch.addToSuperset')"
        >
          <BookmarkPlus class="w-3.5 h-3.5" />
          <span>{{ t('batch.addToSuperset') }}</span>
        </button>

        <button
          @click="emit('batch-add-queue')"
          class="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-500 text-white font-medium shadow-md shadow-purple-600/30 transition-all active:scale-95"
          :title="t('batch.addToQueue')"
        >
          <ListPlus class="w-3.5 h-3.5" />
          <span>{{ t('batch.addToQueue') }}</span>
        </button>

        <button
          @click="emit('open-batch-tag')"
          class="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-500 text-white font-medium shadow-md shadow-purple-600/30 transition-all active:scale-95"
          :title="t('batch.batchTag')"
        >
          <Tag class="w-3.5 h-3.5" />
          <span>{{ t('batch.batchTag') }}</span>
        </button>

        <button
          @click="emit('batch-play-slideshow')"
          class="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium shadow-md shadow-indigo-600/30 transition-all active:scale-95"
          :title="t('batch.playSelected')"
        >
          <Play class="w-3.5 h-3.5 fill-current" />
          <span>{{ t('batch.playSelected') }}</span>
        </button>

        <button
          @click="emit('cancel-batch')"
          class="p-1.5 rounded-xl hover:bg-white/10 text-gray-400 hover:text-white transition-colors ml-1"
          :title="t('batch.cancelSelection')"
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>
  </Transition>

  <!-- Batch Add to Superset Dialog Modal -->
  <Transition
    enter-active-class="transition duration-150 ease-out"
    enter-from-class="opacity-0 scale-95"
    enter-to-class="opacity-100 scale-100"
    leave-active-class="transition duration-100 ease-in"
    leave-from-class="opacity-100 scale-100"
    leave-to-class="opacity-0 scale-95"
  >
    <div
      v-if="showBatchSupersetModal"
      class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md"
      @click.self="emit('update:showBatchSupersetModal', false)"
    >
      <div
        class="w-full max-w-md bg-gray-900 border border-pink-500/30 rounded-2xl p-5 shadow-2xl text-left"
        style="background-color: var(--bg-surface-elevated);"
      >
        <div class="flex items-center justify-between border-b border-white/10 pb-3 mb-4">
          <h3 class="text-sm font-semibold text-white flex items-center gap-2">
            <BookmarkPlus class="w-4 h-4 text-pink-400" />
            <span>{{ t('batch.batchSupersetTitle', { count: selectedCount }) }}</span>
          </h3>
          <button
            @click="emit('update:showBatchSupersetModal', false)"
            class="text-gray-400 hover:text-white p-1 rounded-lg"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="mb-4">
          <label class="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-2">
            {{ t('batch.selectExistingSuperset') }}
          </label>
          <div v-if="supersets.length > 0" class="max-h-48 overflow-y-auto space-y-1.5 pr-1">
            <button
              v-for="sup in supersets"
              :key="sup.id"
              @click="emit('batch-add-to-superset', sup)"
              class="w-full flex items-center justify-between p-2.5 rounded-xl bg-white/5 hover:bg-pink-600/20 hover:border-pink-500/30 border border-transparent text-gray-200 hover:text-pink-200 transition-all text-xs font-medium"
            >
              <span>{{ tData(sup.name) }}</span>
              <span class="text-[11px] text-gray-500 font-mono">{{ sup.unit_count }}</span>
            </button>
          </div>
          <div v-else class="text-xs text-gray-400 py-2">
            {{ t('batch.noSupersetYet') }}
          </div>
        </div>

        <div class="pt-3 border-t border-white/10">
          <label class="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-2">
            {{ t('batch.createAndAddSuperset') }}
          </label>
          <div class="flex items-center gap-2">
            <input
              :value="batchNewSupersetName"
              @input="emit('update:batchNewSupersetName', $event.target.value)"
              type="text"
              :placeholder="t('batch.newSupersetPlaceholder')"
              class="flex-grow bg-white/5 border border-white/10 rounded-xl px-3 py-2 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-pink-500"
              @keyup.enter="emit('batch-create-and-add-superset')"
            />
            <button
              @click="emit('batch-create-and-add-superset')"
              class="bg-pink-600 hover:bg-pink-500 text-white text-xs font-medium px-4 py-2 rounded-xl transition-all shrink-0"
            >
              {{ t('batch.createAndSaveBtn') }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </Transition>

  <!-- Batch Tagging Modal -->
  <Transition
    enter-active-class="transition duration-150 ease-out"
    enter-from-class="opacity-0 scale-95"
    enter-to-class="opacity-100 scale-100"
    leave-active-class="transition duration-100 ease-in"
    leave-from-class="opacity-100 scale-100"
    leave-to-class="opacity-0 scale-95"
  >
    <div
      v-if="showBatchTagModal"
      class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md"
      @click.self="emit('update:showBatchTagModal', false)"
    >
      <div
        class="w-full max-w-md bg-gray-900 border border-purple-500/30 rounded-2xl p-5 shadow-2xl text-left"
        style="background-color: var(--bg-surface-elevated);"
      >
        <div class="flex items-center justify-between border-b border-white/10 pb-3 mb-4">
          <h3 class="text-sm font-semibold text-white flex items-center gap-2">
            <Tag class="w-4 h-4 text-purple-400" />
            <span>{{ t('batch.batchTagModalTitle', { count: selectedCount }) }}</span>
          </h3>
          <button
            @click="emit('update:showBatchTagModal', false)"
            class="text-gray-400 hover:text-white p-1 rounded-lg"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="mb-3">
          <label class="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-1.5">
            {{ t('batch.step1SelectCategory') }}
          </label>
          <div class="grid grid-cols-4 gap-1 p-1 bg-black/30 rounded-xl border border-white/5 text-xs">
            <button
              v-for="cat in batchCategoryTabs"
              :key="cat.code"
              @click="emit('update:batchTagCategory', cat.code); emit('update:batchSelectedTagId', null)"
              :class="[
                'py-1 px-1.5 rounded-lg text-center font-medium truncate transition-colors cursor-pointer',
                batchTagCategory === cat.code
                  ? 'bg-purple-600 text-white shadow-sm'
                  : 'text-gray-400 hover:text-white hover:bg-white/5'
              ]"
              :title="cat.label"
            >
              {{ cat.label }}
            </button>
          </div>
        </div>

        <div class="mb-4">
          <label class="text-[11px] font-semibold text-gray-400 uppercase tracking-wider block mb-1.5">
            {{ t('batch.step2SelectTag') }}
          </label>
          <input
            :value="batchTagSearchQuery"
            @input="emit('update:batchTagSearchQuery', $event.target.value)"
            type="text"
            :placeholder="t('batch.searchTagPlaceholder')"
            class="w-full bg-white/5 border border-white/10 rounded-lg px-2.5 py-1.5 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-purple-500/50 mb-2"
          />
          <div class="max-h-48 overflow-y-auto space-y-1 pr-1">
            <button
              v-for="tItem in batchFilteredTags"
              :key="tItem.id"
              @click="emit('update:batchSelectedTagId', tItem.id)"
              :class="[
                'w-full flex items-center justify-between p-2 rounded-xl text-xs transition-all text-left border',
                batchSelectedTagId === tItem.id
                  ? 'bg-purple-600/30 text-purple-200 border-purple-500/50 font-semibold'
                  : 'bg-white/5 border-white/5 text-gray-300 hover:bg-white/10 hover:text-white'
              ]"
            >
              <span class="truncate">{{ tData(tItem.display_path || tItem.name) }}</span>
              <span class="text-[10px] text-gray-400 font-mono">{{ tFacet(tItem.class_code, tItem.class_name) }}</span>
            </button>
            <div v-if="batchFilteredTags.length === 0" class="text-xs text-gray-500 text-center py-4">
              {{ t('batch.noMatchingTag') }}
            </div>
          </div>
        </div>

        <div class="flex items-center gap-2 mb-4 p-2.5 rounded-xl bg-black/30 border border-white/5">
          <input
            id="batchPrimaryLanding"
            :checked="batchIsPrimaryLanding"
            @change="emit('update:batchIsPrimaryLanding', $event.target.checked)"
            type="checkbox"
            class="rounded bg-white/10 border-white/20 text-purple-600 focus:ring-purple-500"
          />
          <label for="batchPrimaryLanding" class="text-xs text-gray-300 cursor-pointer select-none">
            {{ t('batch.setPrimaryCheckbox') }}
          </label>
        </div>

        <div class="flex items-center justify-end gap-2">
          <button
            @click="emit('update:showBatchTagModal', false)"
            class="px-3 py-1.5 rounded-xl bg-white/5 hover:bg-white/10 text-gray-300 text-xs transition-colors"
          >
            {{ t('common.cancel') }}
          </button>
          <button
            @click="emit('confirm-batch-tag')"
            :disabled="!batchSelectedTagId"
            class="px-4 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-500 disabled:opacity-40 text-white font-medium text-xs shadow-md shadow-purple-600/30 transition-all active:scale-95"
          >
            {{ t('batch.confirmBatchTag') }}
          </button>
        </div>
      </div>
    </div>
  </Transition>
</template>
