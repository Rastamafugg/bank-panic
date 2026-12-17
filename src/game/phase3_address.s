; HVEN=1 destination window. A=absolute scanline, B=ring byte column.
; PAR1 is private to drawing; the raster handler never changes MMU mappings.
p3_address
        pshs b
        tfr a,b
        lsrb
        lsrb
        lsrb
        lsrb
        lsrb
        stb GIME_PAR+1
        anda #31
        adda #$20
        puls b
        tfr d,x
        rts
; Translate the legacy packed address in D to the single ring window.
p3_packed_address
        subd #$2000
        lslb
        rola
        lsrb
        lbra p3_address
        ifndef P3_CORE_HELPERS
p3_packed_ring
        subd #$2000
        lslb
        rola
        lsrb
        addb RING_BYTE
        lbra p3_address
        endc
; Advance one physical row, retaining the column, all data registers and U/Y.
p3_next_row
        leax 256,x
        cmpx #$4000
        blo p3_next_mapped
        leax -$2000,x
        inc GIME_PAR+1
p3_next_mapped
        rts
; Copy CLIP_WIDTH bytes. X/U are preserved; wrap only the destination column.
        ifndef P3_CORE_HELPERS
p3_ring_copy
        tfr x,d
        addb CLIP_WIDTH
        bcs p3_ring_copy_wrap
        jmp copy_clipped_row
p3_ring_copy_wrap
        pshs x,u
        lda CLIP_WIDTH
        pshs a
        ; Two exact-width linear copies replace the per-byte wrapped loop.
        ; Preserve the caller's geometry and source/destination registers.
        tfr x,d
        negb
        stb CLIP_WIDTH
        pshs b
        lbsr copy_clipped_row
        ldb ,s
        leau b,u
        tfr x,d
        clrb
        tfr d,x
        lda 1,s
        suba ,s
        sta CLIP_WIDTH
        lbsr copy_clipped_row
        leas 1,s
        puls a
        sta CLIP_WIDTH
        puls x,u,pc
        endc
