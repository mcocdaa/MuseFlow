<script setup>
import { nextTick, ref } from 'vue'
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  ArrowRight,
  X,
  Music,
  Image as ImageIcon,
  Video,
  Play,
  ListPlus,
  FolderOpen,
  ExternalLink,
  MinusCircle,
  Star,
  Plus,
} from 'lucide-vue-next'
import { apiUrl, revealInExplorer, openWithDefaultApp } from '../api'
import { t, tData, tFacet } from '../i18n'

const props = defineProps({
  selectedItem: { type: Object, required: true },
  selectedItemTags: { type: Array, default: () => [] },
  allTagsFlat: { type: Array, default: () => [] },
  availableTagSuggestions: { type: Array, default: () => [] },
  unitSuggestions: { type: Object, default: null },
  itemAlgorithmStats: { type: Object, default: null },
  supersets: { type: Array, default: () => [] },
  selectedSupersetId: { type: [Number, String, null], default: null },
  selectedMissingFacet: { type: String, default: null },
  totalUntaggedCount: { type: Number, default: 0 },
  isAddingTag: { type: Boolean, default: false },
  tagSearchQuery: { type: String, default: '' },
  showAlgoDetails: { type: Boolean, default: false },
  isAudioUnit: { type: Function, required: true },
  getTagBadgeStyle: { type: Function, required: true },
  formatBytes: { type: Function, required: true },
})

const emit = defineEmits([
  'prev-item',
  'next-item',
  'next-untagged',
  'close',
  'play-item',
  'add-to-queue',
  'remove-from-superset',
  'open-taxonomy',
  'toggle-primary-landing',
  'remove-tag',
  'open-add-tag',
  'update:isAddingTag',
  'update:tagSearchQuery',
  'update:showAlgoDetails',
  'create-and-assign-tag',
  'assign-tag',
  'quick-assign-suggestion',
  'append-rate',
  'add-to-superset',
])

const tagInputRef = ref(null)

const handleOpenAddTag = async () => {
  emit('open-add-tag')
  await nextTick()
  tagInputRef.value?.focus()
}
</script>

<template>
  <aside
    class="md:col-span-3 border rounded-2xl p-4 flex flex-col gap-4 transition-all duration-200 overflow-y-auto max-h-[calc(100vh-100px)]"
    style="background-color: var(--bg-surface); border-color: var(--border-color);"
  >
    <!-- 1. Header -->
    <div class="flex items-center justify-between pb-3 border-b border-white/5 text-xs select-none">
      <div class="flex items-center gap-1 text-gray-400">
        <button
          @click="emit('prev-item')"
          class="p-1.5 rounded-lg hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
          :title="t('workplace.prevItem')"
        >
          <ChevronLeft class="w-4 h-4" />
        </button>
        <button
          @click="emit('next-item')"
          class="p-1.5 rounded-lg hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
          :title="t('workplace.nextItem')"
        >
          <ChevronRight class="w-4 h-4" />
        </button>
      </div>

      <div class="flex items-center gap-2">
        <button
          v-if="selectedMissingFacet || totalUntaggedCount > 0"
          @click="emit('next-untagged')"
          class="flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] text-amber-300/90 hover:text-amber-200 hover:bg-amber-500/10 transition-colors cursor-pointer"
          :title="t('workplace.nextUntaggedTitle')"
        >
          <ArrowRight class="w-3 h-3 text-amber-400" />
          <span>{{ t('workplace.untaggedBtn') }}</span>
        </button>
        <button
          @click="emit('close')"
          class="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
          :title="t('workplace.closeInspector')"
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>

    <!-- 2. Media Preview Thumbnail -->
    <div
      @click="emit('play-item', selectedItem)"
      class="group relative w-full aspect-video rounded-xl bg-black/50 border border-white/10 overflow-hidden cursor-pointer flex items-center justify-center shadow-sm select-none"
    >
      <component
        :is="isAudioUnit(selectedItem) ? Music : (selectedItem.unit_type === 'image' ? ImageIcon : Video)"
        class="w-10 h-10 text-white/10 absolute z-0"
      />
      <img
        v-if="selectedItem.cover_path || selectedItem.unit_type === 'video' || selectedItem.unit_type === 'image' || selectedItem.dynamic_attributes?.image_count > 0"
        :src="apiUrl(`/stream/thumbnail/${selectedItem.id}`)"
        class="relative z-10 w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
        @error="(e) => e.target.style.display = 'none'"
      />
      <div class="absolute inset-0 z-20 bg-black/25 group-hover:bg-black/10 transition-colors flex items-center justify-center">
        <div class="w-10 h-10 rounded-full bg-black/60 backdrop-blur-md border border-white/20 flex items-center justify-center text-white group-hover:scale-110 group-hover:bg-purple-600 transition-all shadow-lg">
          <Play class="w-4 h-4 fill-current ml-0.5" />
        </div>
      </div>
    </div>

    <!-- 3. Title & Metadata -->
    <div>
      <h3 class="text-sm font-semibold text-white break-words leading-snug">
        {{ tData(selectedItem.title) }}
      </h3>
      <div class="flex items-center gap-2 text-[11px] text-gray-400 mt-1 font-mono whitespace-nowrap">
        <span class="capitalize">{{ selectedItem.unit_type === 'bundle' ? t('workplace.typeBundle') : tData(selectedItem.unit_type) }}</span>
        <span>·</span>
        <span>{{ t('workplace.filesCount', { count: selectedItem.files?.length || 1 }) }}</span>
        <span v-if="selectedItem.files?.[0]?.file_size">· {{ formatBytes(selectedItem.files[0].file_size) }}</span>
      </div>
    </div>

    <!-- 4. Action Bar -->
    <div class="flex items-center gap-2 select-none">
      <button
        @click="emit('play-item', selectedItem)"
        class="flex-1 flex items-center justify-center gap-1.5 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 text-white text-xs py-2 px-3 rounded-xl shadow-sm transition-all font-medium active:scale-95 cursor-pointer"
      >
        <Play class="w-3.5 h-3.5 fill-current" />
        <span>{{ t('workplace.playMain') }}</span>
      </button>
      <button
        @click="emit('add-to-queue', selectedItem)"
        class="p-2 rounded-xl bg-white/5 hover:bg-white/10 text-gray-300 hover:text-white border border-white/10 transition-colors cursor-pointer"
        :title="t('workplace.addToQueue')"
      >
        <ListPlus class="w-4 h-4" />
      </button>
      <button
        @click="revealInExplorer({ unit_id: selectedItem.id })"
        class="p-2 rounded-xl bg-white/5 hover:bg-white/10 text-gray-300 hover:text-white border border-white/10 transition-colors cursor-pointer"
        :title="t('workplace.revealInExplorer')"
      >
        <FolderOpen class="w-4 h-4" />
      </button>
      <button
        @click="openWithDefaultApp({ unit_id: selectedItem.id })"
        class="p-2 rounded-xl bg-white/5 hover:bg-white/10 text-gray-300 hover:text-white border border-white/10 transition-colors cursor-pointer"
        :title="t('workplace.openDefaultApp')"
      >
        <ExternalLink class="w-4 h-4" />
      </button>
      <button
        v-if="selectedSupersetId"
        @click="emit('remove-from-superset', selectedItem, $event)"
        class="p-2 rounded-xl bg-white/5 hover:bg-red-500/20 text-gray-400 hover:text-red-300 border border-white/10 transition-colors cursor-pointer"
        :title="t('workplace.removeFromSuperset')"
      >
        <MinusCircle class="w-4 h-4" />
      </button>
    </div>

    <!-- 5. Tags Section -->
    <div class="space-y-2 pt-2 border-t border-white/5">
      <div class="flex items-center justify-between text-xs text-gray-400 select-none">
        <span class="font-medium text-gray-300">{{ t('workplace.tagsSectionTitle') }}</span>
        <button
          @click="emit('open-taxonomy')"
          class="text-[11px] text-gray-500 hover:text-purple-300 transition-colors cursor-pointer"
          :title="t('workplace.manageTagsTitle')"
        >
          {{ t('workplace.manageTags') }}
        </button>
      </div>

      <div class="flex flex-wrap items-center gap-1.5">
        <span
          v-for="tItem in selectedItemTags"
          :key="tItem.tag_id"
          class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors select-none"
          :class="[
            getTagBadgeStyle(tItem.class_code),
            tItem.is_primary_landing ? 'ring-1 ring-purple-400/50 shadow-xs' : ''
          ]"
          :title="`[${tFacet(tItem.class_code, tItem.class_name)}] ${tData(tItem.display_path || tItem.name)}${tItem.is_primary_landing ? t('workplace.primaryTagSuffix') : ''}`"
        >
          <Star v-if="tItem.is_primary_landing" class="w-2.5 h-2.5 opacity-80 fill-current" />
          <button
            @click="emit('toggle-primary-landing', tItem)"
            class="hover:opacity-80 cursor-pointer"
            :title="tItem.is_primary_landing ? t('workplace.unsetPrimaryTitle') : t('workplace.setPrimaryTitle')"
          >
            {{ tData(tItem.name) }}
          </button>
          <button
            @click="emit('remove-tag', tItem)"
            class="opacity-60 hover:opacity-100 hover:text-red-300 transition-colors cursor-pointer ml-0.5"
            :title="t('workplace.removeTagTitle')"
          >
            <X class="w-3 h-3" />
          </button>
        </span>

        <button
          v-if="!isAddingTag"
          @click="handleOpenAddTag"
          class="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs text-gray-400 hover:text-white bg-white/[0.03] hover:bg-white/10 border border-dashed border-white/15 hover:border-purple-400/40 transition-colors cursor-pointer"
          :title="t('workplace.addTagBtnTitle')"
        >
          <Plus class="w-3 h-3" />
          <span>{{ t('workplace.addTagBtn') }}</span>
        </button>
      </div>

      <!-- Inline Add Tag Input -->
      <div v-if="isAddingTag" class="relative mt-2 p-2 bg-black/60 border border-purple-500/40 rounded-xl space-y-2">
        <div class="flex items-center gap-1.5">
          <input
            ref="tagInputRef"
            :value="tagSearchQuery"
            @input="emit('update:tagSearchQuery', $event.target.value)"
            type="text"
            :placeholder="t('workplace.searchNewTagPlaceholder')"
            class="w-full bg-white/5 border border-white/10 rounded-lg px-2.5 py-1 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-purple-500"
            @keyup.enter="emit('create-and-assign-tag')"
          />
          <button
            @click="emit('update:isAddingTag', false)"
            class="text-gray-400 hover:text-white p-1 cursor-pointer"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>

        <div v-if="availableTagSuggestions.length > 0" class="max-h-32 overflow-y-auto space-y-1">
          <button
            v-for="sug in availableTagSuggestions"
            :key="sug.id"
            @click="emit('assign-tag', sug)"
            class="w-full flex items-center justify-between px-2 py-1 rounded-md bg-white/5 hover:bg-purple-600/25 text-left text-xs text-gray-200 transition-colors cursor-pointer"
          >
            <span class="truncate">{{ tData(sug.display_path || sug.name) }}</span>
            <span class="text-[10px] text-gray-500 shrink-0 ml-1">{{ tFacet(sug.class_code, sug.class_name) }}</span>
          </button>
        </div>
        <div v-if="tagSearchQuery.trim() && !allTagsFlat.some(item => item.name.toLowerCase() === tagSearchQuery.trim().toLowerCase() || tData(item.name).toLowerCase() === tagSearchQuery.trim().toLowerCase())">
          <button
            @click="emit('create-and-assign-tag')"
            class="w-full text-center py-1 text-xs text-purple-300 bg-purple-500/10 hover:bg-purple-500/20 rounded-lg transition-colors cursor-pointer"
          >
            {{ t('workplace.createNewTagBtn', { name: tagSearchQuery.trim() }) }}
          </button>
        </div>
      </div>

      <!-- Quick Suggestions -->
      <div v-if="unitSuggestions?.suggestions?.length > 0" class="flex flex-wrap items-center gap-1 pt-1 text-[11px]">
        <span class="text-[10px] text-gray-500">{{ t('workplace.suggestedPrefix') }}</span>
        <button
          v-for="sug in unitSuggestions.suggestions.slice(0, 4)"
          :key="sug.tag_id"
          @click="emit('quick-assign-suggestion', sug)"
          class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-purple-500/10 hover:bg-purple-500/25 text-purple-300 border border-purple-500/20 text-[10px] transition-colors cursor-pointer"
          :title="tData(sug.reason)"
        >
          <span>+ {{ tData(sug.tag_name) }}</span>
        </button>
      </div>
    </div>

    <!-- 6. Rating -->
    <div class="flex items-center justify-between pt-2 border-t border-white/5 text-xs select-none">
      <span class="font-medium text-gray-300">{{ t('workplace.ratingLabel') }}</span>
      <div class="flex items-center gap-1.5">
        <div class="flex items-center gap-0.5">
          <button
            v-for="s in 5"
            :key="s"
            @click="emit('append-rate', s)"
            class="p-0.5 hover:scale-110 transition-transform cursor-pointer"
            :title="t('workplace.rateStarTitle', { s })"
          >
            <Star
              :class="[
                'w-3.5 h-3.5 transition-colors',
                s <= Math.round(selectedItem.rating || 0)
                  ? 'text-amber-400 fill-amber-400'
                  : 'text-gray-600 hover:text-amber-400/50'
              ]"
            />
          </button>
        </div>
        <span class="font-mono text-gray-400 text-[11px]">
          {{ Number(selectedItem.rating || 0).toFixed(1) }}
        </span>
      </div>
    </div>

    <!-- 7. Attached Files -->
    <div v-if="selectedItem.files && selectedItem.files.length > 1" class="space-y-1.5 pt-2 border-t border-white/5">
      <div class="text-xs font-medium text-gray-300 select-none">
        {{ t('workplace.attachedFilesCount', { count: selectedItem.files.length }) }}
      </div>
      <div class="space-y-1 max-h-36 overflow-y-auto pr-1">
        <div
          v-for="f in selectedItem.files"
          :key="f.id"
          class="flex items-center justify-between px-2 py-1 rounded-lg bg-white/5 text-[11px] text-gray-300"
        >
          <span class="truncate font-mono text-[10px] min-w-0 flex-1 mr-2" :title="f.file_name">{{ f.file_name }}</span>
          <div class="flex items-center gap-1.5 shrink-0">
            <span class="text-[9px] text-gray-500 font-mono">{{ formatBytes(f.file_size) }}</span>
            <button
              @click="revealInExplorer({ file_id: f.id })"
              class="text-blue-400 hover:underline text-[10px] cursor-pointer"
            >
              {{ t('workplace.revealBtn') }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 8. Supersets Quick Link -->
    <div v-if="supersets.length > 0" class="pt-2 border-t border-white/5 space-y-1.5 select-none">
      <div class="text-xs font-medium text-gray-300">{{ t('workplace.addToSupersetSection') }}</div>
      <div class="flex flex-wrap gap-1">
        <button
          v-for="sup in supersets"
          :key="sup.id"
          @click="emit('add-to-superset', sup.id)"
          class="text-[10px] bg-pink-500/10 hover:bg-pink-500/20 text-pink-300 border border-pink-500/25 px-2 py-0.5 rounded-full transition-colors flex items-center gap-1 cursor-pointer"
        >
          <Plus class="w-2.5 h-2.5" />
          <span>{{ tData(sup.name) }}</span>
        </button>
      </div>
    </div>

    <!-- 9. Collapsible Algorithm Metrics -->
    <div v-if="itemAlgorithmStats" class="pt-2 border-t border-white/5 select-none">
      <button
        @click="emit('update:showAlgoDetails', !showAlgoDetails)"
        class="w-full flex items-center justify-between text-[10px] text-gray-500 hover:text-gray-300 transition-colors py-1 cursor-pointer"
      >
        <span>{{ t('workplace.algoMetricsBtn', { score: Number(itemAlgorithmStats.composite_score ?? selectedItem.composite_score ?? 0).toFixed(1) }) }}</span>
        <ChevronDown :class="['w-3 h-3 transition-transform', showAlgoDetails ? 'rotate-180' : '']" />
      </button>

      <div v-if="showAlgoDetails" class="mt-2 p-2.5 rounded-xl bg-black/40 border border-white/5 text-[10px] space-y-1.5 font-mono text-gray-400">
        <div class="flex justify-between">
          <span>{{ t('workplace.explicitScore') }}</span>
          <span class="text-purple-300">+{{ itemAlgorithmStats.explicit.total }} {{ t('workplace.ptsUnit') }}</span>
        </div>
        <div class="flex justify-between">
          <span>{{ t('workplace.implicitScore') }}</span>
          <span class="text-blue-300">+{{ itemAlgorithmStats.implicit.total }} {{ t('workplace.ptsUnit') }} ({{ Math.round(itemAlgorithmStats.implicit.dwell_seconds) }}s)</span>
        </div>
        <div class="flex justify-between text-gray-500 pt-1 border-t border-white/5">
          <span>{{ t('workplace.statusLabel') }}</span>
          <span>{{ itemAlgorithmStats.is_in_cooldown ? t('workplace.statusCooldown') : (itemAlgorithmStats.is_fatigued ? t('workplace.statusFatigued') : t('workplace.statusActive')) }}</span>
        </div>
      </div>
    </div>
  </aside>
</template>
