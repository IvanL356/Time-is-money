<template>
    <div class="file-upload">
        <div class="dropzone" :class="{ 'is-dragover': isDragging }" @dragover.prevent="isDragging = true"
            @dragleave.prevent="isDragging = false" @drop.prevent="onDrop" @click="triggerInput">
            <input type="file" ref="fileInput" class="hidden-input" @change="onFileSelect" multiple />
            <i class="fa-solid fa-cloud-arrow-up dropzone__icon"></i>
            <p class="dropzone__text">Перетащите файлы сюда или <span>выберите на компьютере</span></p>
            <p class="dropzone__hint">PDF, DOCX, XLSX, PNG или JPG (до 5 МБ)</p>
        </div>

        <ul v-if="files.length > 0" class="file-list">
            <li v-for="(file, index) in files" :key="index" class="file-item">
                <i class="fa-solid fa-file-lines file-item__icon"></i>
                <div class="file-item__info">
                    <span class="file-item__name">{{ file.name }}</span>
                    <span class="file-item__size">{{ formatSize(file.size) }}</span>
                </div>
                <button class="file-item__remove" @click="removeFile(index)">
                    <i class="fa-solid fa-xmark"></i>
                </button>
            </li>
        </ul>
    </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

const emit = defineEmits<{
    (e: 'update:files', files: File[]): void
}>()

const fileInput = ref<HTMLInputElement | null>(null)
const isDragging = ref(false)
const files = ref<File[]>([])

function triggerInput() {
    fileInput.value?.click()
}

function onFileSelect(e: Event) {
    const target = e.target as HTMLInputElement
    if (target.files) {
        addFiles(Array.from(target.files))
    }
}

function onDrop(e: DragEvent) {
    isDragging.value = false
    if (e.dataTransfer?.files) {
        addFiles(Array.from(e.dataTransfer.files))
    }
}

function addFiles(newFiles: File[]) {
    const valid = newFiles.filter(f => f.size <= 5 * 1024 * 1024)
    files.value = [...files.value, ...valid]
    emit('update:files', files.value)
}

function removeFile(index: number) {
    files.value.splice(index, 1)
    emit('update:files', files.value)
}

function formatSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B'
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

defineExpose({
    files
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.file-upload {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.hidden-input {
    display: none;
}

.dropzone {
    border: 2px dashed var(--color-line);
    border-radius: var(--radius-md);
    padding: 32px;
    text-align: center;
    cursor: pointer;
    transition: all 0.2s ease;
    background: var(--color-bg-muted);

    &:hover,
    &.is-dragover {
        border-color: var(--color-accent);
        background: var(--color-accent-soft);
    }
}

.dropzone__icon {
    font-size: 32px;
    color: var(--color-accent);
    margin-bottom: 12px;
}

.dropzone__text {
    font-size: 14px;
    color: var(--color-ink);
    margin-bottom: 4px;
}

.dropzone__text span {
    color: var(--color-accent);
    font-weight: 500;
}

.dropzone__hint {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.file-list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.file-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
}

.file-item__icon {
    color: var(--color-accent);
    font-size: 18px;
}

.file-item__info {
    flex: 1;
    display: flex;
    flex-direction: column;
}

.file-item__name {
    font-size: 13px;
    font-weight: 500;
}

.file-item__size {
    font-size: 11px;
    color: var(--color-ink-soft);
}

.file-item__remove {
    background: none;
    border: none;
    color: var(--color-ink-soft);
    cursor: pointer;
    padding: 4px;
    transition: color 0.2s;

    &:hover {
        color: var(--color-negative);
    }
}
</style>