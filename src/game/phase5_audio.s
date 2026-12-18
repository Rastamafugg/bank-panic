        pragma nodollarlocal,6809
        include "dp.inc"
        setdp $00
        org AUDIO_SERVICE
; The sequence numbers consume each request once while retaining the last
; cue IDs for game diagnostics. $FE releases, $FF is the idle sentinel.
service
        ldd AUDIO_TICKS
        addd #1
        std AUDIO_TICKS
        clr AUDIO_DIRTY
        lda AUDIO_MUSIC_SEQUENCE
        cmpa AUDIO_SEEN_MUSIC
        beq effects
        sta AUDIO_SEEN_MUSIC
        lda AUDIO_PENDING_MUSIC
        cmpa #$fe
        bne music_start
        ; Explicit stop-all. New effects requested this frame still start.
        clr TRACKS+16
        clr TRACKS+32
        clr TRACKS+48
music_start
        ldx #TRACKS
        lbsr start_track
effects
        lda AUDIO_SFX_SEQUENCE
        cmpa AUDIO_SEEN_SFX
        beq secondary
        sta AUDIO_SEEN_SFX
        lda AUDIO_PENDING_SFX
        cmpa #7
        bne primary
        ldx #TRACKS
        bra play
primary
        cmpa #12
        beq explode
        cmpa #13
        beq alarm_request
        cmpa AUDIO_EVENT
        bne ordinary
        clr AUDIO_EVENT
ordinary
        ldx #TRACKS+16
play
        lbsr start_track
        bra secondary
alarm_request
        sta AUDIO_ALARM
secondary
        lda AUDIO_EVENT
        beq alarm
        clr AUDIO_EVENT
        ldx #TRACKS+32
        lbsr start_track
alarm
        lda AUDIO_ALARM
        beq mix_frame
        clr AUDIO_ALARM
        ldx #TRACKS+48
        lbsr start_track
mix_frame
        lbra audio_step
explode
        clr AUDIO_ALARM
        clr AUDIO_EVENT
        ldx #TRACKS+16
        lbsr start_track
        lda #14
        ldx #TRACKS+32
        lbsr start_track
        lda #19
        ldx #TRACKS+48
        lbsr start_track
        bra mix_frame
        include "mixer.s"
