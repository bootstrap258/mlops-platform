
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    LinearProgress,
    Stack,
    Typography,
} from '@mui/material'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import VideoFileRoundedIcon from '@mui/icons-material/VideoFileRounded'
import { useState } from 'react'

import {
    completeVideoUpload,
    getVideoPartUploadUrl,
    initiateVideoUpload,
} from '../../services/videoService'
import type { UploadInitiateResponse } from '../../types/video'

const MAX_FILE_SIZE = 1024 * 1024 * 1024
const MAX_CONCURRENT_UPLOADS = 4
const MAX_RETRIES = 3

type UploadStage =
    | 'idle'
    | 'initiating'
    | 'uploading'
    | 'parts-uploaded'
    | 'completing'
    | 'completed'
    | 'failed'

type PartStatus = 'pending' | 'uploading' | 'retrying' | 'uploaded' | 'failed'

interface PartProgress {
    status: PartStatus
    loaded: number
    total: number
    retries: number
}

function formatFileSize(bytes: number): string {
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function uploadPart(
    url: string,
    chunk: Blob,
    onProgress: (loaded: number) => void,
): Promise<void> {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest()

        xhr.open('PUT', url)

        xhr.upload.onprogress = (event) => {
            if (event.lengthComputable) {
                onProgress(event.loaded)
            }
        }

        xhr.onload = () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                resolve()
            } else {
                reject(new Error(`RustFS returned HTTP ${xhr.status}`))
            }
        }

        xhr.onerror = () => reject(new Error('Network error during part upload'))
        xhr.onabort = () => reject(new Error('Part upload was aborted'))

        xhr.send(chunk)
    })
}

function VideoUploadPage() {
    const [selectedFile, setSelectedFile] = useState<File | null>(null)
    const [stage, setStage] = useState<UploadStage>('idle')
    const [session, setSession] = useState<UploadInitiateResponse | null>(null)
    const [partStates, setPartStates] = useState<Record<number, PartProgress>>({})
    const [error, setError] = useState<string | null>(null)

    const uploading =
        stage === 'initiating' ||
        stage === 'uploading' ||
        stage === 'completing'

    const uploadedBytes = Object.values(partStates).reduce(
        (total, part) => total + part.loaded,
        0,
    )

    const progress = selectedFile
        ? Math.min(100, (uploadedBytes / selectedFile.size) * 100)
        : 0

    const activeUploads = Object.values(partStates).filter(
        (part) => part.status === 'uploading',
    ).length

    const completedParts = Object.values(partStates).filter(
        (part) => part.status === 'uploaded',
    ).length

    function handleFileSelection(file: File | undefined) {
        setError(null)
        setSession(null)
        setPartStates({})
        setStage('idle')

        if (!file) {
            setSelectedFile(null)
            return
        }

        if (!file.name.toLowerCase().endsWith('.mp4')) {
            setSelectedFile(null)
            setError('Only MP4 video files are supported.')
            return
        }

        if (file.size === 0 || file.size > MAX_FILE_SIZE) {
            setSelectedFile(null)
            setError('The video must be greater than 0 bytes and no larger than 1 GiB.')
            return
        }

        setSelectedFile(file)
    }

    async function uploadAllParts(
        file: File,
        uploadSession: UploadInitiateResponse,
    ) {
        const { video_id, upload_session_id, part_size_bytes, expected_parts } =
            uploadSession

        let nextPartNumber = 1
        let firstFailure: Error | null = null

        async function uploadWorker() {
            while (!firstFailure) {
                const partNumber = nextPartNumber
                nextPartNumber += 1

                if (partNumber > expected_parts) {
                    return
                }

                const start = (partNumber - 1) * part_size_bytes
                const end = Math.min(start + part_size_bytes, file.size)
                const chunk = file.slice(start, end)

                let partUploaded = false

                for (let attempt = 0; attempt <= MAX_RETRIES; attempt += 1) {
                    try {
                        setPartStates((previous) => ({
                            ...previous,
                            [partNumber]: {
                                ...previous[partNumber],
                                status: 'uploading',
                                loaded: 0,
                                total: chunk.size,
                                retries: attempt,
                            },
                        }))

                        const urlResponse = await getVideoPartUploadUrl(
                            video_id,
                            upload_session_id,
                            partNumber,
                        )

                        await uploadPart(
                            urlResponse.upload_url,
                            chunk,
                            (loaded) => {
                                setPartStates((previous) => ({
                                    ...previous,
                                    [partNumber]: {
                                        ...previous[partNumber],
                                        loaded,
                                    },
                                }))
                            },
                        )

                        setPartStates((previous) => ({
                            ...previous,
                            [partNumber]: {
                                ...previous[partNumber],
                                status: 'uploaded',
                                loaded: chunk.size,
                            },
                        }))

                        partUploaded = true
                        break
                    } catch (cause) {
                        if (attempt === MAX_RETRIES) {
                            setPartStates((previous) => ({
                                ...previous,
                                [partNumber]: {
                                    ...previous[partNumber],
                                    status: 'failed',
                                },
                            }))

                            firstFailure =
                                cause instanceof Error
                                    ? cause
                                    : new Error(`Part ${partNumber} failed`)
                        } else {
                            setPartStates((previous) => ({
                                ...previous,
                                [partNumber]: {
                                    ...previous[partNumber],
                                    status: 'retrying',
                                    loaded: 0,
                                    retries: attempt + 1,
                                },
                            }))
                        }
                    }
                }

                if (!partUploaded) {
                    return
                }
            }
        }

        await Promise.all(
            Array.from({ length: MAX_CONCURRENT_UPLOADS }, () => uploadWorker()),
        )

        if (firstFailure) {
            throw firstFailure
        }
    }

    async function finishUpload(
        uploadSession: UploadInitiateResponse,
    ) {
        setError(null)
        setStage('completing')

        try {
            const result = await completeVideoUpload(
                uploadSession.video_id,
                uploadSession.upload_session_id,
            )

            if (result.upload_status !== 'UPLOADED') {
                throw new Error(
                    `Unexpected upload status: ${result.upload_status}`,
                )
            }

            setStage('completed')
        } catch (cause) {
            setStage('parts-uploaded')
            setError(
                cause instanceof Error
                    ? `All parts are uploaded, but completion failed: ${cause.message}. Retry completion without uploading the parts again.`
                    : 'Completion failed. Retry completion without uploading the parts again.',
            )
        }
    }

    async function handleUpload() {
        if (!selectedFile) return

        setError(null)
        setSession(null)
        setPartStates({})
        setStage('initiating')

        try {
            const uploadSession = await initiateVideoUpload({
                original_filename: selectedFile.name,
                content_type: 'video/mp4',
                file_size_bytes: selectedFile.size,
            })

            setSession(uploadSession)

            const initialPartStates: Record<number, PartProgress> = {}

            for (let partNumber = 1; partNumber <= uploadSession.expected_parts; partNumber += 1) {
                const start = (partNumber - 1) * uploadSession.part_size_bytes
                const end = Math.min(
                    start + uploadSession.part_size_bytes,
                    selectedFile.size,
                )

                initialPartStates[partNumber] = {
                    status: 'pending',
                    loaded: 0,
                    total: end - start,
                    retries: 0,
                }
            }

            setPartStates(initialPartStates)
            setStage('uploading')

            await uploadAllParts(selectedFile, uploadSession)

            setStage('parts-uploaded')

            await finishUpload(uploadSession)
        } catch (cause) {
            setStage('failed')
            setError(
                cause instanceof Error ? cause.message : 'The upload failed.',
            )
        }
    }

    function getStatusColor(status: PartStatus) {
        switch (status) {
            case 'uploaded':
                return 'success'
            case 'uploading':
                return 'info'
            case 'retrying':
                return 'warning'
            case 'failed':
                return 'error'
            default:
                return 'default'
        }
    }

    function getStatusLabel(status: PartStatus) {
        switch (status) {
            case 'uploaded':
                return 'Uploaded'
            case 'uploading':
                return 'Uploading'
            case 'retrying':
                return 'Retrying'
            case 'failed':
                return 'Failed'
            default:
                return 'Pending'
        }
    }

    return (
        <Box sx={{ p: { xs: 2, md: 4 }, maxWidth: 1000 }}>
            <Typography variant="h4" sx={{ fontWeight: 800, mb: 1 }}>
                Upload Video
            </Typography>

            <Typography color="text.secondary" sx={{ mb: 3 }}>
                Upload MP4 videos to the platform for processing and annotation.
            </Typography>

            <Card sx={{ border: 1, borderColor: 'divider', backgroundImage: 'none' }}>
                <CardContent sx={{ p: { xs: 2, md: 4 } }}>
                    <Stack sx={{ gap: 3 }}>
                        <Box>
                            <Stack
                                direction="row"
                                sx={{
                                    alignItems: 'center',
                                    justifyContent: 'space-between',
                                    flexWrap: 'wrap',
                                    gap: 2,
                                }}
                            >
                                <Box>
                                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                                        Select a video
                                    </Typography>
                                    <Typography color="text.secondary" variant="body2">
                                        MP4 format · Maximum file size 1 GiB
                                    </Typography>
                                </Box>

                                <Button
                                    component="label"
                                    variant="outlined"
                                    startIcon={<VideoFileRoundedIcon />}
                                    disabled={uploading}
                                >
                                    Choose MP4 file
                                    <input
                                        hidden
                                        type="file"
                                        accept=".mp4,video/mp4"
                                        onChange={(event) =>
                                            handleFileSelection(event.target.files?.[0])
                                        }
                                    />
                                </Button>
                            </Stack>
                        </Box>

                        {selectedFile && (
                            <Box>
                                <Typography sx={{ fontWeight: 600 }}>
                                    {selectedFile.name}
                                </Typography>
                                <Typography variant="body2" color="text.secondary">
                                    {formatFileSize(selectedFile.size)}
                                </Typography>
                            </Box>
                        )}

                        {error && (
                            <Alert severity="error">
                                {error}
                            </Alert>
                        )}

                        {session && (
                            <Alert severity="info">
                                Upload session created. Expected parts: {session.expected_parts}.
                            </Alert>
                        )}

                        {uploading && (
                            <Box>
                                <Stack
                                    direction="row"
                                    sx={{
                                        mb: 1,
                                        justifyContent: 'space-between',
                                    }}
                                >
                                    <Typography variant="body2">
                                        {stage === 'initiating'
                                            ? 'Creating upload session...'
                                            : 'Uploading parts...'}
                                    </Typography>
                                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                                        {progress.toFixed(1)}%
                                    </Typography>
                                </Stack>

                                <LinearProgress
                                    variant="determinate"
                                    value={progress}
                                />

                                <Typography
                                    variant="caption"
                                    color="text.secondary"
                                    sx={{ mt: 1, display: 'block' }}
                                >
                                    {formatFileSize(uploadedBytes)} of{' '}
                                    {formatFileSize(selectedFile?.size ?? 0)}
                                </Typography>
                            </Box>
                        )}

                        {session && (
                            <Box>
                                <Stack
                                    direction="row"
                                    sx={{
                                        justifyContent: 'space-between',
                                        flexWrap: 'wrap',
                                        gap: 1,
                                        mb: 2,
                                    }}
                                >
                                    <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
                                        Part upload details
                                    </Typography>

                                    <Typography variant="body2" color="text.secondary">
                                        {completedParts}/{session.expected_parts} uploaded
                                        {' · '}
                                        {activeUploads}/{MAX_CONCURRENT_UPLOADS} active
                                    </Typography>
                                </Stack>

                                <Stack sx={{ gap: 2 }}>
                                    {Array.from(
                                        { length: session.expected_parts },
                                        (_, index) => index + 1,
                                    ).map((partNumber) => {
                                        const part = partStates[partNumber]

                                        if (!part) return null

                                        const partProgress = part.total > 0
                                            ? (part.loaded / part.total) * 100
                                            : 0

                                        return (
                                            <Box
                                                key={partNumber}
                                                sx={{
                                                    p: 2,
                                                    border: 1,
                                                    borderColor: 'divider',
                                                    borderRadius: 2,
                                                }}
                                            >
                                                <Stack
                                                    direction="row"
                                                    sx={{
                                                        justifyContent: 'space-between',
                                                        alignItems: 'center',
                                                        flexWrap: 'wrap',
                                                        gap: 1,
                                                        mb: 1,
                                                    }}
                                                >
                                                    <Typography sx={{ fontWeight: 600 }}>
                                                        Part {partNumber}
                                                    </Typography>

                                                    <Stack
                                                        direction="row"
                                                        sx={{
                                                            alignItems: 'center',
                                                            gap: 1,
                                                        }}
                                                    >
                                                        {part.retries > 0 && (
                                                            <Typography
                                                                variant="caption"
                                                                color="text.secondary"
                                                            >
                                                                Retries: {part.retries}
                                                            </Typography>
                                                        )}

                                                        <Chip
                                                            size="small"
                                                            label={getStatusLabel(part.status)}
                                                            color={getStatusColor(part.status)}
                                                        />
                                                    </Stack>
                                                </Stack>

                                                <LinearProgress
                                                    variant="determinate"
                                                    value={partProgress}
                                                    color={
                                                        part.status === 'failed'
                                                            ? 'error'
                                                            : 'primary'
                                                    }
                                                />

                                                <Typography
                                                    variant="caption"
                                                    color="text.secondary"
                                                    sx={{ mt: 0.75, display: 'block' }}
                                                >
                                                    {formatFileSize(part.loaded)} of{' '}
                                                    {formatFileSize(part.total)}
                                                    {' · '}
                                                    {partProgress.toFixed(1)}%
                                                </Typography>
                                            </Box>
                                        )
                                    })}
                                </Stack>
                            </Box>
                        )}
                        {stage === 'parts-uploaded' && (
                            <Alert severity="warning">
                                All {session?.expected_parts} parts are uploaded.
                                Completion is pending. You can retry completion without
                                uploading the parts again.
                            </Alert>
                        )}

                        {stage === 'completing' && (
                            <Alert severity="info">
                                All parts uploaded. The server is assembling and verifying
                                your video in RustFS...
                            </Alert>
                        )}

                        {stage === 'completed' && (
                            <Alert severity="success">
                                Video uploaded successfully! The final MP4 object has
                                been verified and marked as UPLOADED.
                            </Alert>
                        )}

                        <Button
                            variant="contained"
                            size="large"
                            startIcon={<CloudUploadRoundedIcon />}
                            disabled={
                                !selectedFile ||
                                uploading ||
                                stage === 'completed'
                            }
                            onClick={() => {
                                if (stage === 'parts-uploaded' && session) {
                                    void finishUpload(session)
                                } else {
                                    void handleUpload()
                                }
                            }}
                        >
                            {stage === 'initiating'
                                ? 'Starting...'
                                : stage === 'uploading'
                                    ? 'Uploading...'
                                    : stage === 'completing'
                                        ? 'Completing...'
                                        : stage === 'parts-uploaded'
                                            ? 'Retry Completion'
                                            : stage === 'completed'
                                                ? 'Upload Completed'
                                                : 'Start Upload'}
                        </Button>
                    </Stack>
                </CardContent>
            </Card>
        </Box>
    )
}

export default VideoUploadPage
