        pragma nodollarlocal,6809
        include "dp.inc"
        setdp $00
        org $C000
        fcc "DK"
boot_entry
        orcc #$50
        clr GIME_INIT1
        lda #LOW_PAGE
        sta GIME_PAR
        lda #RESIDENT_PAGE
        sta GIME_PAR+6
        lda #CORE_PAGE
        sta GIME_PAR+7
        lda #$6C
        sta GIME_INIT0
        sta SAM_CART
        sta SAM_FAST
        clr GIME_IRQ
        clr GIME_FIRQ
        lds #STACK_TOP
        clra
        tfr a,dp
        ldx #0
boot_clear
        clr ,x+
        cmpx #$100
        blo boot_clear
        lbsr boot_audio_init
        leax loader_start,pcr
        ldy #LOADER_RAM
boot_relocate
        lda ,x+
        sta ,y+
        cmpy #LOADER_RAM+loader_end-loader_start
        blo boot_relocate
        jmp LOADER_RAM
        include "audio_init.s"
loader_start
        leax bank_signatures,pcr
        ldy #BOOT_SIG0
boot_next_bank
        lda BOOT_BANK_INDEX
        sta BANK_SELECT
        ldd $DFFE
        std ,y++
        cmpd ,x++
        lbne bad_signature
        inc BOOT_BANK_INDEX
        lda BOOT_BANK_INDEX
        cmpa #4
        blo boot_next_bank
        leau boot_stream_table,pcr
boot_next_stream
        ifdef PHASE6
        ; ZX0 references the last three completed pages in $4000..$9FFF.
        ldd GIME_PAR+3
        std GIME_PAR+2
        lda GIME_PAR+5
        sta GIME_PAR+4
        endc
        lda ,u+
        sta BANK_SELECT
        lda ,u+
        sta GIME_PAR+5
        ldx ,u++
        ldd ,u++
        std BOOT_SRC_END
        ldd ,u++
        std BOOT_SUM
        pshs u
        ldu #$A000
        lbsr zx0_decompress
        cmpx BOOT_SRC_END
        lbne bad_stream
        cmpu #$C000
        lbne bad_stream
        ldx #$A000
        clra
        clrb
boot_checksum
        adda ,x+
        adca #0
        cmpa #255
        bne checksum_a_ok
        clra
checksum_a_ok
        pshs a
        addb ,s+
        adcb #0
        cmpb #255
        bne checksum_b_ok
        clrb
checksum_b_ok
        cmpx #$C000
        blo boot_checksum
        exg a,b
        cmpd BOOT_SUM
        lbne bad_checksum
        puls u
        inc BOOT_STREAMS
        lda BOOT_STREAMS
        cmpa #3
        bne boot_not_loading
        lbsr boot_loading_video
boot_not_loading
        lda BOOT_STREAMS
        cmpa #BOOT_STREAM_COUNT
        blo boot_next_stream
        orcc #$50
boot_loading_disable_irq
        clr GIME_IRQ
        lda GIME_IRQ
        clr GMC_BANK
        clr $0071
boot_allram
        sta SAM_ALLRAM
        lda #RESIDENT_STAGE
        sta GIME_PAR+4
        lda #RESIDENT_PAGE
        sta GIME_PAR+5
        bsr copy_page
        lda #CORE_STAGE
        sta GIME_PAR+4
        lda #CORE_PAGE
        sta GIME_PAR+5
        bsr copy_page
        lda #$A5
        sta BOOT_FLAG
boot_handoff
        jmp $C000
copy_page
        ldx #$8000
        ldy #$A000
copy_words
        ldd ,x++
        std ,y++
        cmpx #$A000
        blo copy_words
        ldx #$8000
        ldy #$A000
copy_compare
        ldd ,x++
        cmpd ,y++
        bne bad_copy
        cmpx #$A000
        blo copy_compare
        rts
bad_signature
        lda BOOT_BANK_INDEX
        ora #$10
        bra boot_failed
bad_checksum
        lda #$30
        bra boot_failed
bad_stream
        lda #$20
        bra boot_failed
bad_copy
        lda #$40
boot_failed
        sta BOOT_ERROR
boot_halt
        bra boot_halt
        include "zx0.s"
        include "gmc_loading.s"
        include "streams.inc"
loader_end
        ifgt loader_end-loader_start-$1A00
        error "Relocated loader overlaps stack"
        endc
