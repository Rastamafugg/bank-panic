; Preserve the cartridge input selection before and after enabling the master.
boot_audio_init
        lda #$34
        sta PIA_CRA
        ldb #$3C
        stb PIA_CRB
        sta PIA2_CRB
        bsr boot_audio_mute
        lda #$3C
        sta PIA2_CRB
boot_audio_mute
        lda #$9F
        bsr boot_psg_write
        lda #$BF
        bsr boot_psg_write
        lda #$DF
        bsr boot_psg_write
        lda #$FF
boot_psg_write
        sta GMC_PSG
        nop
        nop
        nop
        nop
        rts
