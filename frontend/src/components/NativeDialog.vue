<script setup>
import { ref, watch, nextTick, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  variant: { type: String, default: 'modal' },
  dialogClass: { type: String, default: '' },
  closeOnBackdrop: { type: Boolean, default: true },
})

const emit = defineEmits(['close'])
const dialogRef = ref(null)

const syncDialog = async (isOpen) => {
  await nextTick()
  const el = dialogRef.value
  if (!el) return
  if (isOpen) {
    if (!el.open) {
      if (typeof el.showModal === 'function') {
        el.showModal()
      } else {
        el.setAttribute('open', '')
      }
    }
  } else {
    if (el.open) {
      if (typeof el.close === 'function') {
        el.close()
      } else {
        el.removeAttribute('open')
      }
    }
    el.returnValue = ''
  }
}

watch(() => props.open, syncDialog, { immediate: true })
onMounted(() => syncDialog(props.open))
onUnmounted(() => {
  const el = dialogRef.value
  if (el?.open && typeof el.close === 'function') {
    el.close()
    el.returnValue = ''
  }
})

const handleCancel = (e) => {
  e.preventDefault()
  emit('close')
}

const handleClick = (e) => {
  if (props.closeOnBackdrop && e.target === dialogRef.value) {
    emit('close')
  }
}
</script>

<template>
  <dialog
    ref="dialogRef"
    class="mf-native-dialog"
    :class="[`mf-native-dialog--${variant}`, dialogClass]"
    @cancel="handleCancel"
    @click="handleClick"
  >
    <slot v-if="open" />
  </dialog>
</template>
