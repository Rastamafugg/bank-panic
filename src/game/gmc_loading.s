; Relocatable loading setup and forced physical-$3F IRQ, adapted from BNJ.
boot_loading_video
        pshs u
        lda $FF21
        anda #$3E
        bita #$20
        bne loading_pia_ok
        anda #$37
loading_pia_ok
        sta $FF21
        leax loading_filled_ram,pcr
        ldy #$0100
loading_data_copy
        lda ,x+
        sta ,y+
        cmpy #$0100+64+140
        blo loading_data_copy
        leax loading_irq,pcr
        ldy #$FE00
loading_irq_copy
        lda ,x+
        sta ,y+
        cmpy #$FE00+loading_irq_end-loading_irq
        blo loading_irq_copy
        lda #$7E
        sta IRQ_VECTOR
        ldd #$FE00
        std IRQ_VECTOR+1
        leax loading_palette,pcr
        ldy #GIME_PALETTE
loading_palette_copy
        lda ,x+
        sta ,y+
        cmpy #GIME_PALETTE+16
        blo loading_palette_copy
        lda #$80
        sta $FF98
        lda #$1A               ; 192 lines, 128 bytes/line (256 px), 16 colors
        sta $FF99
        clr $FF9A
        clr $FF9C
        ldd #$1000
        std $FF9D
        clr $FF9F
        lda #8
        sta GIME_IRQ
        lda GIME_IRQ
loading_visible
        andcc #$EF
        puls u,pc
loading_irq
        lda GIME_IRQ
        bita #8
        beq loading_irq_done
        inc BOOT_LOADING_TICKS
        lda BOOT_LOADING_TICKS
        anda #7
        bne loading_irq_done
        lda GIME_PAR+5
loading_save_par
        pshs a
        ldb BOOT_LOADING_OFFSET
        cmpb #20
        blo loading_index_ok
        clrb
loading_index_ok
        stb BOOT_LOADING_OFFSET
        lda #7
        mul
        ldx #$0140
        leax d,x
        lda 2,x
        adda #FB_B_PAGE
        sta GIME_PAR+5
        ldd 3,x
        addd #$A000
        tfr d,y
        ldx #$0100
        lda BOOT_LOADING_OFFSET
        bita #1
        beq loading_glyph_selected
        leax 32,x
loading_glyph_selected
        ldb #8
loading_glyph_row
        lda ,x+
        sta ,y+
        lda ,x+
        sta ,y+
        lda ,x+
        sta ,y+
        lda ,x+
        sta ,y+
        leay 124,y
        decb
        bne loading_glyph_row
        inc BOOT_LOADING_OFFSET
        inc BOOT_LOADING_UPDATES
        puls a
loading_restore_par
        sta GIME_PAR+5
loading_restored
loading_irq_done
        rti
loading_irq_end
        ifgt loading_irq_end-loading_irq-$F7
        error "Loading handler overlaps IRQ vector"
        endc
loading_filled_ram
        includebin "loading_filled_glyph.bin"
        includebin "loading_empty_glyph.bin"
loading_progress_ram
        include "loading_progress.inc"
loading_palette
        includebin "gime_palette.bin"
