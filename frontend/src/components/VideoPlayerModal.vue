<script setup>
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { usePlayerStore } from '../stores/playerStore'
import { useMediaStore } from '../stores/mediaStore'
import { locale, t, tData } from '../i18n'
import {
  X,
  Heart,
  Star,
  ChevronUp,
  ChevronDown,
  FolderOpen,
  ExternalLink,
  Layers,
  Subtitles,
  Maximize,
  PictureInPicture2,
  Sliders,
  Type,
  MoveVertical,
  ListVideo,
  Plus,
  Video,
  Volume2,
  VolumeX,
  Volume1,
  Snowflake
} from 'lucide-vue-next'
import { revealInExplorer, openWithDefaultApp, apiUrl } from '../api'
import NativeDialog from './NativeDialog.vue'

const playerStore = usePlayerStore()
const mediaStore = useMediaStore()
const videoRef = ref(null)
const containerRef = ref(null)

const activeCueText = ref('')
const showSubtitleSettings = ref(false)
const isDraggingSubtitle = ref(false)

const currentUnit = computed(() => playerStore.activeVideoUnit)

const primaryFile = computed(() => {
  if (!currentUnit.value?.files) return null
  return currentUnit.value.files.find(f => f.role === 'primary' || f.role === 'video') || currentUnit.value.files[0]
})

const subtitleFile = computed(() => {
  if (!currentUnit.value?.files) return null
  return currentUnit.value.files.find(f => f.role === 'subtitle')
})

const videoStreamUrl = computed(() => {
  if (!primaryFile.value) return ''
  return apiUrl(`/stream/file/${primaryFile.value.id}`)
})

const subtitleStreamUrl = computed(() => {
  if (!subtitleFile.value) return ''
  return apiUrl(`/stream/subtitle/${subtitleFile.value.id}`)
})

const toggleFullscreen = () => {
  if (!document.fullscreenElement) {
    if (containerRef.value?.requestFullscreen) {
      containerRef.value.requestFullscreen().catch(() => {})
    }
  } else {
    if (document.exitFullscreen) {
      document.exitFullscreen().catch(() => {})
    }
  }
}

const togglePlayPause = () => {
  if (!videoRef.value) return
  if (videoRef.value.paused) {
    videoRef.value.play().catch(() => {})
  } else {
    videoRef.value.pause()
  }
}

const handleKeyDown = (e) => {
  if (!playerStore.videoModalOpen) return
  if (e.isComposing || e.keyCode === 229) return
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target?.tagName) || e.target?.isContentEditable) return

  if (e.key === ' ' || e.code === 'Space') {
    e.preventDefault()
    togglePlayPause()
  } else if (e.key === 'ArrowLeft') {
    e.preventDefault()
    if (videoRef.value) {
      videoRef.value.currentTime = Math.max(0, videoRef.value.currentTime - 5)
    }
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    if (videoRef.value) {
      videoRef.value.currentTime = Math.min(videoRef.value.duration || 99999, videoRef.value.currentTime + 5)
    }
  } else if (e.key === 'f' || e.key === 'F') {
    e.preventDefault()
    toggleFullscreen()
  } else if (e.key === 'p' || e.key === 'P') {
    e.preventDefault()
    playerStore.minimizeVideoToPiP()
  } else if (e.key === 'm' || e.key === 'M') {
    e.preventDefault()
    playerStore.toggleVideoMute()
    syncVideoVolume()
    playerStore.showToast(playerStore.videoVolume === 0 ? t('player.toastMuted') : t('player.toastVolume', { pct: Math.round(playerStore.videoVolume * 100) }))
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    const newVol = Math.min(1, Math.round((playerStore.videoVolume + 0.05) * 100) / 100)
    playerStore.setVideoVolume(newVol)
    syncVideoVolume()
    playerStore.showToast(t('player.toastVolume', { pct: Math.round(newVol * 100) }))
  } else if (e.key === 'ArrowDown') {
    e.preventDefault()
    const newVol = Math.max(0, Math.round((playerStore.videoVolume - 0.05) * 100) / 100)
    playerStore.setVideoVolume(newVol)
    syncVideoVolume()
    playerStore.showToast(t('player.toastVolume', { pct: Math.round(newVol * 100) }))
  } else if (e.key === ']' || e.key === 'PageDown') {
    e.preventDefault()
    playerStore.nextVideo()
  } else if (e.key === '[' || e.key === 'PageUp') {
    e.preventDefault()
    playerStore.prevVideo()
  }
}

const syncVideoVolume = () => {
  if (videoRef.value) {
    videoRef.value.volume = playerStore.videoVolume
    videoRef.value.muted = (playerStore.videoVolume === 0)
  }
}

watch(() => playerStore.videoVolume, (vol) => {
  if (videoRef.value) {
    videoRef.value.volume = vol
    videoRef.value.muted = (vol === 0)
  }
})

const syncSubtitleCue = () => {
  if (!videoRef.value) return
  const tracks = videoRef.value.textTracks
  if (!tracks || tracks.length === 0) return
  const track = tracks[0]
  if (track.mode !== 'hidden') {
    track.mode = 'hidden'
  }
  const t = videoRef.value.currentTime
  if (track.activeCues && track.activeCues.length > 0) {
    activeCueText.value = track.activeCues[0].text
  } else if (track.cues && track.cues.length > 0) {
    let matched = ''
    for (let i = 0; i < track.cues.length; i++) {
      const c = track.cues[i]
      if (t >= c.startTime && t <= c.endTime) {
        matched = c.text
        break
      }
    }
    activeCueText.value = matched
  } else {
    activeCueText.value = ''
  }
}

// Subtitle cue detection
const setupSubtitleTracking = () => {
  if (!videoRef.value) return
  const tracks = videoRef.value.textTracks
  if (tracks && tracks.length > 0) {
    tracks[0].mode = 'hidden'
    tracks[0].oncuechange = () => syncSubtitleCue()
  }
  const trackEl = videoRef.value.querySelector('track')
  if (trackEl) {
    trackEl.addEventListener('load', () => {
      if (trackEl.track) {
        trackEl.track.mode = 'hidden'
      }
      syncSubtitleCue()
    })
  }
  syncSubtitleCue()
}

// Subtitle drag handling
const startSubtitleDrag = (e) => {
  isDraggingSubtitle.value = true
  window.addEventListener('mousemove', onSubtitleDrag)
  window.addEventListener('mouseup', stopSubtitleDrag)
}

const onSubtitleDrag = (e) => {
  if (!isDraggingSubtitle.value || !containerRef.value) return
  const rect = containerRef.value.getBoundingClientRect()
  const distFromBottom = rect.bottom - e.clientY
  const pct = Math.round((distFromBottom / rect.height) * 100)
  playerStore.setSubtitleVerticalPercent(pct)
}

const stopSubtitleDrag = () => {
  isDraggingSubtitle.value = false
  window.removeEventListener('mousemove', onSubtitleDrag)
  window.removeEventListener('mouseup', stopSubtitleDrag)
}

const onVideoEnded = () => {
  if (playerStore.videoQueueIndex < playerStore.videoQueue.length - 1) {
    playerStore.nextVideo()
  }
}

const onVideoError = (e) => {
  console.warn('Video playback error:', e)
  playerStore.showToast(t('player.toastLoadError'))
}

watch([() => playerStore.videoModalOpen, currentUnit], ([isOpen, newVal], [, oldVal]) => {
  activeCueText.value = ''
  if (isOpen) {
    setTimeout(() => {
      if (videoRef.value) {
        videoRef.value.currentTime = 0
        syncVideoVolume()
        if (oldVal && newVal?.id !== oldVal?.id) {
          videoRef.value.play().catch(() => {})
        }
        setupSubtitleTracking()
      }
    }, 150)
  }
})

onMounted(() => {
  window.addEventListener('keydown', handleKeyDown)
  syncVideoVolume()
  setTimeout(setupSubtitleTracking, 300)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeyDown)
  window.removeEventListener('mousemove', onSubtitleDrag)
  window.removeEventListener('mouseup', stopSubtitleDrag)
})

const toggleFavorite = () => {
  if (currentUnit.value) {
    mediaStore.toggleFavorite(currentUnit.value.id)
    currentUnit.value.is_favorite = !currentUnit.value.is_favorite
    playerStore.showToast(currentUnit.value.is_favorite ? t('player.toastFavAdded') : t('player.toastFavRemoved'))
  }
}

const hoveredStar = ref(0)
const getStarFillPercent = (s) => {
  if (hoveredStar.value > 0) {
    return s <= hoveredStar.value ? 100 : 0
  }
  const rating = Number(currentUnit.value?.rating || 0)
  if (s <= rating) return 100
  if (s - 1 >= rating) return 0
  return Math.round((rating - (s - 1)) * 100)
}

const setRating = async (stars) => {
  if (currentUnit.value) {
    const updated = await mediaStore.updateRating(currentUnit.value.id, stars)
    if (updated && updated.rating !== undefined) {
      currentUnit.value.rating = updated.rating
    }
    const finalRating = Number(currentUnit.value.rating || stars).toFixed(1)
    playerStore.showToast(t('player.toastRateSuccess', { stars, rating: finalRating }))
  }
}

const addToCooldown = async () => {
  if (currentUnit.value) {
    await mediaStore.addToCooldown(currentUnit.value.id, 14, t('player.cooldownReason'))
    playerStore.showToast(t('player.toastCooldownAdded'))
  }
}
</script>

<template>
  <NativeDialog
    :open="Boolean(playerStore.videoModalOpen && currentUnit)"
    variant="fullscreen"
    :close-on-backdrop="false"
    @close="playerStore.closeVideo()"
  >
  <div
    class="relative w-full h-full bg-black/95 flex items-center justify-center backdrop-blur-xl animate-fade-in select-none"
  >
    <!-- Close & Controls button -->
    <div class="absolute top-5 right-5 z-40 flex items-center gap-2">
      <!-- Subtitle Styling & Config Popover -->
      <div v-if="subtitleFile" class="relative">
        <button
          @click="showSubtitleSettings = !showSubtitleSettings"
          class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white/80 hover:text-white transition-colors"
          :title="t('player.subtitleSettingsTip')"
        >
          <Sliders class="w-5 h-5" />
        </button>

        <div
          v-if="showSubtitleSettings"
          class="absolute right-0 top-full mt-2 w-64 p-3 bg-neutral-900 border border-white/15 rounded-2xl shadow-2xl backdrop-blur-xl text-xs space-y-3 z-50"
        >
          <div class="font-semibold text-white flex items-center justify-between pb-1.5 border-b border-white/10">
            <span>{{ t('player.subtitlePanelTitle') }}</span>
            <button @click="showSubtitleSettings = false" class="text-gray-400 hover:text-white">
              <X class="w-3.5 h-3.5" />
            </button>
          </div>

          <!-- Vertical drag hint -->
          <div class="flex items-center justify-between text-gray-300">
            <span class="flex items-center gap-1.5">
              <MoveVertical class="w-3.5 h-3.5 text-purple-400" />
              <span>{{ t('player.verticalHeight') }}</span>
            </span>
            <span class="font-mono text-purple-300 font-semibold">{{ playerStore.subtitleConfig.verticalPercent }}%</span>
          </div>

          <!-- Font Size Selector -->
          <div>
            <div class="text-[11px] text-gray-400 mb-1.5 flex items-center gap-1">
              <Type class="w-3.5 h-3.5" />
              <span>{{ t('player.fontSize') }}</span>
            </div>
            <div class="grid grid-cols-4 gap-1">
              <button
                v-for="size in [
                  { id: 'sm', label: t('player.sizeSm') },
                  { id: 'md', label: t('player.sizeMd') },
                  { id: 'lg', label: t('player.sizeLg') },
                  { id: 'xl', label: t('player.sizeXl') }
                ]"
                :key="size.id"
                @click="playerStore.setSubtitleFontSize(size.id)"
                :class="[
                  'py-1 rounded-lg text-center transition-colors',
                  playerStore.subtitleConfig.fontSize === size.id
                    ? 'bg-purple-600 text-white font-semibold'
                    : 'bg-white/5 text-gray-300 hover:bg-white/10'
                ]"
              >
                {{ size.label }}
              </button>
            </div>
          </div>

          <!-- Background Style Selector -->
          <div>
            <div class="text-[11px] text-gray-400 mb-1.5">{{ t('player.bgMode') }}</div>
            <div class="grid grid-cols-2 gap-1.5">
              <button
                @click="playerStore.setSubtitleStyle('shadow')"
                :class="[
                  'py-1 px-2 rounded-lg text-center transition-colors',
                  playerStore.subtitleConfig.style === 'shadow'
                    ? 'bg-purple-600 text-white font-semibold'
                    : 'bg-white/5 text-gray-300 hover:bg-white/10'
                ]"
              >
                {{ t('player.styleOutline') }}
              </button>
              <button
                @click="playerStore.setSubtitleStyle('glass')"
                :class="[
                  'py-1 px-2 rounded-lg text-center transition-colors',
                  playerStore.subtitleConfig.style === 'glass'
                    ? 'bg-purple-600 text-white font-semibold'
                    : 'bg-white/5 text-gray-300 hover:bg-white/10'
                ]"
              >
                {{ t('player.styleGlass') }}
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Series Episode Drawer Toggle -->
      <button
        v-if="playerStore.videoQueue.length > 1"
        @click="playerStore.toggleVideoDrawer()"
        class="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs transition-colors whitespace-nowrap"
        :class="playerStore.videoDrawerOpen ? 'bg-purple-600 text-white font-medium shadow-md' : 'bg-white/10 hover:bg-white/20 text-white/90'"
      >
        <ListVideo class="w-4 h-4" />
        <span>{{ t('player.episodesBtn', { count: playerStore.videoQueue.length }) }}</span>
      </button>

      <!-- Interactive Volume Control Slider -->
      <div class="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/10 backdrop-blur-md border border-white/10 hover:bg-white/15 transition-all group/vol">
        <button
          @click="playerStore.toggleVideoMute()"
          class="p-1 rounded-full text-white/80 hover:text-white transition-colors"
        >
          <VolumeX v-if="playerStore.videoVolume === 0" class="w-4 h-4 text-rose-400" />
          <Volume1 v-else-if="playerStore.videoVolume < 0.5" class="w-4 h-4 text-purple-300" />
          <Volume2 v-else class="w-4 h-4 text-purple-300" />
        </button>
        <input
          type="range"
          min="0"
          max="1"
          step="0.05"
          :value="playerStore.videoVolume"
          @input="playerStore.setVideoVolume($event.target.value)"
          class="w-16 md:w-24 h-1.5 bg-white/20 rounded-lg appearance-none cursor-pointer accent-purple-400 hover:accent-purple-300"
        />
        <span class="text-[11px] font-mono text-gray-300 w-8 text-right select-none">
          {{ Math.round(playerStore.videoVolume * 100) }}%
        </span>
      </div>

      <!-- Picture-in-Picture / Minimize to Mini-window button -->
      <button
        @click="playerStore.minimizeVideoToPiP()"
        class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white/80 hover:text-white transition-colors"
        :title="t('player.pipTip')"
      >
        <PictureInPicture2 class="w-5 h-5 text-indigo-400" />
      </button>

      <!-- Fullscreen button -->
      <button
        @click="toggleFullscreen"
        class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white/80 hover:text-white transition-colors"
        :title="t('player.fullscreenTip')"
      >
        <Maximize class="w-5 h-5" />
      </button>

      <!-- Close button -->
      <button
        data-testid="video-close-btn"
        @click="playerStore.closeVideo()"
        class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white/80 hover:text-white transition-colors"
        :title="t('player.closeTip')"
      >
        <X class="w-6 h-6" />
      </button>
    </div>


    <!-- Main Container -->
    <div ref="containerRef" class="relative w-full h-full max-w-5xl max-h-[90vh] flex flex-col items-center justify-center px-4 pr-16 md:pr-20 py-4">
      <!-- 16:9 Video Stage -->
      <div class="relative w-full max-w-4xl aspect-video flex items-center justify-center overflow-hidden rounded-2xl bg-black shadow-2xl border border-white/10">
        <video
          ref="videoRef"
          :src="videoStreamUrl"
          controls
          playsinline
          class="w-full h-full object-contain"
          @loadedmetadata="() => { syncVideoVolume(); setupSubtitleTracking(); }"
          @play="syncVideoVolume"
          @timeupdate="syncSubtitleCue"
          @seeked="syncSubtitleCue"
          @ended="onVideoEnded"
          @error="onVideoError"
        >
          <!-- Automatic WebVTT Subtitle Loading -->
          <track
            v-if="subtitleFile"
            :src="subtitleStreamUrl"
            kind="subtitles"
            :srclang="locale === 'en' ? 'en' : 'zh'"
            :label="t('player.subtitlesTrackLabel')"
            default
          />
        </video>

        <!-- Custom Interactive Draggable Subtitle Display (Cleanly above bottom controls bar) -->
        <div
          v-if="subtitleFile && activeCueText"
          @mousedown.prevent="startSubtitleDrag"
          class="absolute inset-x-0 flex justify-center z-30 select-none cursor-ns-resize group/sub pointer-events-auto"
          :style="{ bottom: `${Math.max(15, playerStore.subtitleConfig.verticalPercent)}%` }"
          :title="t('player.dragSubtitleTip')"
        >
          <div
            class="transition-all duration-100 px-4 py-1.5 rounded-xl max-w-2xl text-center leading-relaxed font-sans"
            :class="[
              playerStore.subtitleConfig.style === 'glass'
                ? 'bg-black/80 backdrop-blur-md border border-white/20 text-white shadow-2xl'
                : 'text-white drop-shadow-[0_2px_4px_rgba(0,0,0,0.9)] [text-shadow:_0_2px_8px_rgb(0_0_0_/_95%),_0_0_3px_rgb(0_0_0_/_95%)]',
              playerStore.subtitleConfig.fontSize === 'sm' ? 'text-sm' :
              playerStore.subtitleConfig.fontSize === 'lg' ? 'text-2xl font-semibold' :
              playerStore.subtitleConfig.fontSize === 'xl' ? 'text-3xl font-bold' : 'text-lg font-medium',
              isDraggingSubtitle ? 'ring-2 ring-purple-500 scale-105' : 'group-hover/sub:ring-1 group-hover/sub:ring-white/30'
            ]"
          >
            {{ tData(activeCueText) }}
          </div>
        </div>
      </div>

      <!-- Dedicated Video Info Footer Below Video Stage (Zero overlap with video controls) -->
      <div class="w-full max-w-4xl mt-3 px-1 flex items-center justify-between gap-4">
        <div class="flex items-center gap-3 min-w-0">
          <h2 class="text-base font-bold text-white truncate">
            {{ tData(currentUnit.title) }}
          </h2>
          <div class="flex items-center gap-1.5 shrink-0">
            <span
              v-if="currentUnit.unit_type === 'bundle'"
              class="flex items-center gap-1 bg-purple-600/90 text-white text-[11px] font-semibold px-2 py-0.5 rounded-md whitespace-nowrap"
            >
              <Layers class="w-3 h-3" />
              <span>{{ t('player.bundleBadge') }}</span>
            </span>
            <span
              v-if="subtitleFile"
              class="flex items-center gap-1 bg-emerald-600/90 text-white text-[11px] font-semibold px-2 py-0.5 rounded-md whitespace-nowrap"
            >
              <Subtitles class="w-3 h-3" />
              <span>{{ t('player.autoSubtitlesBadge') }}</span>
            </span>
            <span class="text-xs text-gray-400 font-medium whitespace-nowrap">
              {{ tData(currentUnit.collection_name) || t('player.uncategorized') }}
            </span>
          </div>
        </div>
      </div>

      <!-- TikTok-style Vertical Side Actions (Right Side, Vertically Centered) -->
      <div class="absolute right-3 md:right-6 top-1/2 -translate-y-1/2 flex flex-col items-center gap-3.5 z-20">
        <!-- Prev Video button -->
        <button
          @click="playerStore.prevVideo()"
          :disabled="playerStore.videoQueueIndex <= 0"
          :class="[
            'p-2.5 rounded-full bg-white/10 text-white backdrop-blur-md transition-all',
            playerStore.videoQueueIndex <= 0 ? 'opacity-30 cursor-not-allowed' : 'hover:bg-white/20 active:scale-95'
          ]"
          :title="t('player.prevTip')"
        >
          <ChevronUp class="w-5 h-5" />
        </button>

        <button
          @click="playerStore.nextVideo()"
          :disabled="playerStore.videoQueueIndex >= playerStore.videoQueue.length - 1"
          :class="[
            'p-2.5 rounded-full bg-white/10 text-white backdrop-blur-md transition-all',
            playerStore.videoQueueIndex >= playerStore.videoQueue.length - 1 ? 'opacity-30 cursor-not-allowed' : 'hover:bg-white/20 active:scale-95'
          ]"
          :title="t('player.nextTip')"
        >
          <ChevronDown class="w-5 h-5" />
        </button>

        <!-- Favorite -->
        <button
          @click="toggleFavorite"
          class="flex flex-col items-center gap-1 text-white"
        >
          <div class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 backdrop-blur-md transition-all active:scale-125">
            <Heart
              :class="[
                'w-5 h-5',
                currentUnit.is_favorite ? 'text-rose-500 fill-rose-500' : 'text-white'
              ]"
            />
          </div>
          <span class="text-[10px] text-gray-300 whitespace-nowrap">{{ t('player.like') }}</span>
        </button>

        <!-- Star Rating Action -->
        <button
          @click="setRating(currentUnit.rating >= 5 ? 1 : Math.floor(currentUnit.rating) + 1)"
          class="flex flex-col items-center gap-1 text-white cursor-pointer"
        >
          <div class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 backdrop-blur-md transition-all active:scale-125">
            <Star
              :class="[
                'w-5 h-5',
                currentUnit.rating > 0 ? 'text-amber-400 fill-amber-400' : 'text-white'
              ]"
            />
          </div>
          <span class="text-[10px] text-gray-300 font-mono whitespace-nowrap">
            {{ currentUnit.rating > 0 ? Number(currentUnit.rating).toFixed(1) : t('player.rate') }}
          </span>
        </button>

        <!-- Open in Explorer -->
        <button
          @click="revealInExplorer({ unit_id: currentUnit.id })"
          class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white backdrop-blur-md transition-all"
        >
          <FolderOpen class="w-4 h-4 text-blue-400" />
        </button>

        <!-- Open in Default App -->
        <button
          @click="openWithDefaultApp({ unit_id: currentUnit.id })"
          class="p-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white backdrop-blur-md transition-all"
        >
          <ExternalLink class="w-4 h-4 text-purple-400" />
        </button>
      </div>
    </div>

    <!-- Series Episode Drawer Slide-over -->
    <Transition
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="translate-x-full"
      enter-to-class="translate-x-0"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="translate-x-0"
      leave-to-class="translate-x-full"
    >
      <div
        v-if="playerStore.videoDrawerOpen"
        class="fixed right-0 top-0 bottom-0 w-80 sm:w-96 z-50 p-6 flex flex-col shadow-2xl border-l border-white/10 backdrop-blur-2xl"
        style="background-color: var(--bg-surface-elevated);"
      >
        <!-- Drawer Header -->
        <div class="flex items-center justify-between pb-3 border-b border-white/10">
          <div>
            <div class="flex items-center gap-2">
              <ListVideo class="w-4 h-4 text-purple-400" />
              <span class="text-sm font-semibold text-white">{{ t('player.episodesDrawerTitle') }}</span>
              <span class="text-xs px-2 py-0.5 rounded-full bg-white/10 text-purple-300 font-mono">
                {{ playerStore.videoQueue.length }}
              </span>
            </div>
            <p class="text-[11px] text-gray-400 mt-1 truncate max-w-[240px]">
              {{ tData(currentUnit.collection_name) }}
            </p>
          </div>
          <button
            @click="playerStore.toggleVideoDrawer()"
            class="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-white/10 transition-colors"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <!-- Toolbar: Add series to background -->
        <div class="py-2.5 border-b border-white/10 flex items-center justify-between">
          <button
            @click="playerStore.addMultipleToBgQueue(playerStore.videoQueue)"
            class="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-medium text-purple-200 bg-purple-600/20 hover:bg-purple-600/30 border border-purple-500/30 transition-all"
          >
            <Plus class="w-3.5 h-3.5 text-purple-400" />
            <span>{{ t('player.enqueueSeriesBtn') }}</span>
          </button>
        </div>

        <!-- Episode List -->
        <div class="flex-grow overflow-y-auto pr-1 py-3 space-y-1.5">
          <div
            v-for="(unit, idx) in playerStore.videoQueue"
            :key="unit.track_key || `${unit.id}_${idx}`"
            @click="playerStore.selectVideoIndex(idx)"
            :class="[
              'group p-2.5 rounded-xl border flex items-center justify-between gap-2 cursor-pointer transition-all select-none',
              idx === playerStore.videoQueueIndex
                ? 'bg-purple-600/25 border-purple-500/40 text-purple-200 shadow-sm'
                : 'bg-white/5 border-transparent text-gray-300 hover:bg-white/10 hover:border-white/10'
            ]"
          >
            <div class="flex items-center gap-2 truncate">
              <span class="text-[11px] font-mono text-gray-500 w-5 text-center shrink-0">
                {{ (idx + 1).toString().padStart(2, '0') }}
              </span>
              <span class="text-xs font-medium truncate" :title="tData(unit.title)">
                {{ tData(unit.title) }}
              </span>
            </div>

            <div class="flex items-center gap-1 shrink-0">
              <Video
                v-if="idx === playerStore.videoQueueIndex"
                class="w-3.5 h-3.5 text-purple-400 mr-1 animate-pulse"
              />
              <span v-if="unit.duration_seconds" class="text-[10px] font-mono text-gray-500">
                {{ Math.floor(unit.duration_seconds / 60) }}:{{ Math.floor(unit.duration_seconds % 60).toString().padStart(2, '0') }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </Transition>
  </div>
  </NativeDialog>
</template>

<style scoped>
/* Hide native default browser cue text and native loading spinner so custom overlay renders cleanly */
video::cue {
  display: none !important;
  opacity: 0 !important;
  color: transparent !important;
  background: transparent !important;
  background-color: transparent !important;
}
video::-webkit-media-controls-loading-panel,
video::-webkit-media-controls-overlay-play-button {
  display: none !important;
  opacity: 0 !important;
}
</style>
